/// A SQL filter as a quantum search: `SELECT * FROM t WHERE amount > :bound`.
namespace RealityChecks.DataWarehouse {
    import Shared.RealityChecks.Shared.*;
    import Std.Arithmetic.ApplyIfGreaterL;
    import Std.Arithmetic.ApplyIfLessL;
    import Std.Arrays.Chunks;
    import Std.Arrays.Zipped;
    import Std.Convert.IntAsBigInt;
    import Std.Diagnostics.Fact;
    import Std.Math.BitSizeI;
    import Std.TableLookup.Select;

    /// Flip `flag` when the value is above the bound, or below it if `below` is true.
    /// The value is unsigned with its lowest bit first, and is left unchanged.
    operation FlagMatch(bound : Int, below : Bool, value : Qubit[], flag : Qubit) : Unit is Adj {
        Fact(bound >= 0, "Bounds are unsigned.");
        // The library names describe the bound: "less" means bound < value.
        if below {
            ApplyIfGreaterL(X, IntAsBigInt(bound), value, flag);
        } else {
            ApplyIfLessL(X, IntAsBigInt(bound), value, flag);
        }
    }

    /// The oracle: flip `flag` for every row that passes the filter. Reads the table once and
    /// then clears what it read, so nothing but the flag changes.
    operation MarkMatchingRows(
        load : (Qubit[], Qubit[]) => Unit is Adj,
        valueBits : Int,
        bound : Int,
        below : Bool,
        address : Qubit[],
        flag : Qubit
    ) : Unit is Adj {
        use value = Qubit[valueBits];
        within {
            load(address, value);
        } apply {
            FlagMatch(bound, below, value, flag);
        }
    }

    /// The same oracle with the select-swap read, which clears its own workspace.
    operation MarkMatchingRowsBySwap(
        table : Int[],
        swapBits : Int,
        valueBits : Int,
        bound : Int,
        below : Bool,
        address : Qubit[],
        flag : Qubit
    ) : Unit is Adj {
        WithSwapRead(table, swapBits, valueBits, address, FlagMatch(bound, below, _, flag));
    }

    /// The oracle for a search over blocks of rows: flip `flag` for every block that holds a match.
    /// The table is cut into blocks of 2^blockBits rows, and `address` picks a block, not a row. The
    /// whole block is loaded side by side and the filter runs on every row in it.
    ///
    /// With `oneMatch`, each matching row flips the flag directly. That is cheaper, but two matches in
    /// one block would cancel out, so it is only right if no block holds more than one. Otherwise each
    /// row gets its own flag, and the block is marked if any of them is set.
    operation MarkMatchingBlocks(
        table : Int[],
        blockBits : Int,
        valueBits : Int,
        bound : Int,
        below : Bool,
        oneMatch : Bool,
        address : Qubit[],
        flag : Qubit
    ) : Unit is Adj {
        let blockRows = 1 <<< blockBits;
        use words = Qubit[valueBits * blockRows];
        let rows = Chunks(valueBits, words);
        within {
            Select(BlockContents(table, blockRows, valueBits), address, words);
        } apply {
            if oneMatch {
                for row in rows {
                    FlagMatch(bound, below, row, flag);
                }
            } else {
                use matched = Qubit[blockRows];
                within {
                    for (row, match) in Zipped(rows, matched) {
                        FlagMatch(bound, below, row, match);
                    }
                    ApplyToEachA(X, matched);
                } apply {
                    // Flip the flag unless every row failed the filter.
                    Controlled X(matched, flag);
                    X(flag);
                }
            }
        }
    }

    /// Search once over the blocks and return the block measured. The caller must look through its
    /// rows in the ordinary way. Every block must be full, so fill the table up first.
    operation SearchBlocksOnce(
        table : Int[],
        blockBits : Int,
        valueBits : Int,
        bound : Int,
        below : Bool,
        oneMatch : Bool,
        steps : Int
    ) : Int {
        let addressBits = BitSizeI(Length(table) - 1) - blockBits;
        Fact(Length(table) == 1 <<< (addressBits + blockBits), "Fill the table up to a power of two.");
        Fact(addressBits >= 1, "A search needs at least two blocks.");
        use address = Qubit[addressBits];
        let mark = MarkMatchingBlocks(table, blockBits, valueBits, bound, below, oneMatch, _, _);
        PrepareAmplified(PrepareUniformSuperposition, mark, steps, address);
        return MeasureInteger(address);
    }

    /// Search once with a chosen number of Grover steps and return the row number measured.
    /// The caller must check that row, because the result is only probably a match.
    operation SearchOnce(
        table : Int[],
        valueBits : Int,
        bound : Int,
        below : Bool,
        steps : Int
    ) : Int {
        Fact(Length(table) >= 2, "A search needs at least two rows.");
        use address = Qubit[BitSizeI(Length(table) - 1)];
        let mark = MarkMatchingRows(LoadTable(table, _, _), valueBits, bound, below, _, _);
        PrepareAmplified(PrepareUniformSuperposition, mark, steps, address);
        return MeasureInteger(address);
    }

    /// `SELECT COUNT(*)` with the same filter: run `power` Grover steps `shots` times and return how
    /// often the measured row matched. Each measured row is an ordinary number, so it is checked with
    /// one ordinary look at the table. A shot therefore makes `power` oracle calls and no more.
    operation CountMatches(
        table : Int[],
        valueBits : Int,
        bound : Int,
        below : Bool,
        power : Int,
        shots : Int
    ) : Int {
        mutable good = 0;
        for _ in 1..shots {
            let row = SearchOnce(table, valueBits, bound, below, power);
            // Spare addresses read zero in the oracle, so they must here too.
            let value = row < Length(table) ? table[row] | 0;
            if below ? value < bound | value > bound {
                set good += 1;
            }
        }
        return good;
    }

    /// Resource estimation only: one oracle call, or one whole Grover step around it.
    operation RunFilterOnce(
        mark : (Qubit[], Qubit) => Unit is Adj,
        addressBits : Int,
        wholeStep : Bool
    ) : Unit {
        use address = Qubit[addressBits];
        if wholeStep {
            GroverStep(PrepareUniformSuperposition, mark, address);
        } else {
            use flag = Qubit();
            mark(address, flag);
        }
    }

    /// Resource estimation only: the filter with real table reads, one row at a time.
    operation EstimateCostedFilter(
        table : Int[],
        valueBits : Int,
        bound : Int,
        below : Bool,
        wholeStep : Bool
    ) : Unit {
        let mark = MarkMatchingRows(LoadTable(table, _, _), valueBits, bound, below, _, _);
        RunFilterOnce(mark, BitSizeI(Length(table) - 1), wholeStep);
    }

    /// Resource estimation only: the filter with real select-swap reads.
    operation EstimateSwapFilter(
        table : Int[],
        swapBits : Int,
        valueBits : Int,
        bound : Int,
        below : Bool,
        wholeStep : Bool
    ) : Unit {
        let mark = MarkMatchingRowsBySwap(table, swapBits, valueBits, bound, below, _, _);
        RunFilterOnce(mark, BitSizeI(Length(table) - 1), wholeStep);
    }

    /// Resource estimation only: the filter run on every row of a block of 2^blockBits rows.
    operation EstimateBlockFilter(
        table : Int[],
        blockBits : Int,
        valueBits : Int,
        bound : Int,
        below : Bool,
        oneMatch : Bool
    ) : Unit {
        let mark = MarkMatchingBlocks(table, blockBits, valueBits, bound, below, oneMatch, _, _);
        RunFilterOnce(mark, BitSizeI(Length(table) - 1) - blockBits, true);
    }

    /// Resource estimation only: the filter with free reads, for a table of any size.
    operation EstimateFreeFilter(
        addressBits : Int,
        valueBits : Int,
        bound : Int,
        below : Bool,
        wholeStep : Bool
    ) : Unit {
        let mark = MarkMatchingRows(ChargeFreeRead, valueBits, bound, below, _, _);
        RunFilterOnce(mark, addressBits, wholeStep);
    }
}
