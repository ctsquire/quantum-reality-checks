namespace RealityChecks.DataWarehouse.Tests {
    import RealityChecks.DataWarehouse.*;
    import Shared.RealityChecks.Shared.*;
    import Std.Diagnostics.*;
    import Std.Math.BitSizeI;

    /// Every value against every bound at 3 and 4 bits, in both directions. The value must
    /// survive and the flag must be right. Bounds include one too large to be stored.
    @Test()
    operation ComparatorIsRightForEveryPair() : Unit {
        for bits in 3..4 {
            for bound in 0..2^bits {
                for number in 0..2^bits - 1 {
                    for below in [false, true] {
                        use value = Qubit[bits];
                        use flag = Qubit();
                        ApplyPauliFromInt(PauliX, true, number, value);
                        FlagMatch(bound, below, value, flag);
                        let expected = if below { number < bound } else { number > bound };
                        Fact(MResetZ(flag) == (if expected { One } else { Zero }), $"Wrong answer for {number} against {bound}, below = {below}.");
                        Fact(MeasureInteger(value) == number, "The comparison changed the value.");
                    }
                }
            }
        }
    }

    /// Flip the sign of the listed rows using plain multi-controlled gates, as a reference.
    operation FlipListedRows(rows : Int[], address : Qubit[]) : Unit is Adj {
        use flag = Qubit();
        within {
            X(flag);
            H(flag);
        } apply {
            for row in rows {
                ApplyControlledOnInt(row, X, address, flag);
            }
        }
    }

    /// The oracle must flip the sign of exactly the matching rows. Undoing the expected flips on
    /// a superposition of every row leaves |0…0⟩ only if no row has a wrong or missing sign and
    /// every helper qubit is clean. Both ways of reading are checked. Rows past the end of the
    /// five-row table must never match.
    @Test()
    operation OracleFlipsExactlyTheMatchingRows() : Unit {
        let five = [7, 2, 5, 0, 6];
        let eight = [3, 3, 7, 0, 1, 4, 6, 4];
        for (table, bound, matches) in [
            (five, 4, [0, 2, 4]),
            (five, 7, []),
            (five, 0, [0, 1, 2, 4]),
            (eight, 3, [2, 5, 6, 7]),
            (eight, 6, [2])
        ] {
            let addressBits = BitSizeI(Length(table) - 1);
            let ordinary = MarkMatchingRows(LoadTable(table, _, _), 3, bound, false, _, _);
            let bySwap = Std.Arrays.MappedOverRange(
                swapBits -> MarkMatchingRowsBySwap(table, swapBits, 3, bound, false, _, _),
                0..addressBits
            );
            for mark in [ordinary] + bySwap {
                use address = Qubit[addressBits];
                PrepareUniformSuperposition(address);
                FlipGoodSign(mark, address);
                FlipListedRows(matches, address);
                Adjoint PrepareUniformSuperposition(address);
                Fact(CheckAllZero(address), $"Wrong rows flipped for bound {bound}.");
            }
        }
    }

    /// The block oracle must flip the sign of exactly the blocks that hold a match. As above, a wrong or
    /// missing sign, or a helper qubit left dirty, stops the last step returning to |0…0⟩.
    /// The tables put no match, one or several in a block, with matches in every position.
    @Test()
    operation BlockOracleFlipsExactlyTheMatchingBlocks() : Unit {
        let several = [3, 3, 7, 0, 1, 4, 6, 4, 0, 0, 1, 2, 7, 7, 7, 7];
        let single = [0, 1, 2, 7, 3, 2, 1, 0, 6, 0, 3, 3, 1, 1, 1, 1];
        for (table, below, oneMatch, blockBits, blocks) in [
            (several, false, false, 1, [1, 2, 3, 6, 7]),
            (several, false, false, 2, [0, 1, 3]),
            (several, false, false, 3, [0, 1]),
            (several, true, false, 2, [0, 1, 2]),
            (single, false, false, 1, [1, 4]),
            (single, false, true, 1, [1, 4]),
            (single, false, true, 2, [0, 2]),
            (single, false, true, 3, [0, 1])
        ] {
            let mark = MarkMatchingBlocks(table, blockBits, 3, 3, below, oneMatch, _, _);
            use address = Qubit[4 - blockBits];
            PrepareUniformSuperposition(address);
            FlipGoodSign(mark, address);
            FlipListedRows(blocks, address);
            Adjoint PrepareUniformSuperposition(address);
            Fact(CheckAllZero(address), $"Wrong blocks of 2^{blockBits} flipped, oneMatch = {oneMatch}.");
        }
    }

    /// Why the cheaper oracle needs at most one match in a block: two flips of the flag cancel.
    @Test()
    operation TwoMatchesInOneBlockCancelInTheOneMatchOracle() : Unit {
        for (oneMatch, expected) in [(true, Zero), (false, One)] {
            use address = Qubit[1];
            use flag = Qubit();
            MarkMatchingBlocks([6, 0, 7, 1, 0, 0, 0, 0], 2, 3, 4, false, oneMatch, address, flag);
            Fact(MResetZ(flag) == expected, $"Unexpected flag with oneMatch = {oneMatch}.");
        }
    }

    /// One matching block in four is found with certainty after one Grover step.
    @Test()
    operation OneStepFindsOneBlockInFour() : Unit {
        for row in 0..7 {
            let table = Std.Arrays.MappedOverRange(index -> if index == row { 6 } else { 2 }, 0..7);
            for oneMatch in [true, false] {
                let block = SearchBlocksOnce(table, 1, 3, 4, false, oneMatch, 1);
                Fact(block == row / 2, $"Missed the block holding row {row}.");
            }
        }
    }

    /// Applying the oracle twice must restore the flag and leave no trace of the table.
    @Test()
    operation OracleTwiceLeavesEverythingClean() : Unit {
        let mark = MarkMatchingRows(LoadTable([3, 3, 7, 0, 1, 4, 6, 4], _, _), 3, 3, false, _, _);
        use address = Qubit[3];
        use flag = Qubit();
        PrepareUniformSuperposition(address);
        mark(address, flag);
        mark(address, flag);
        Adjoint PrepareUniformSuperposition(address);
        Fact(CheckAllZero(address + [flag]), "The oracle left something behind.");
    }

    /// One match in four rows is found with certainty after one Grover step.
    @Test()
    operation OneStepFindsOneRowInFour() : Unit {
        for row in 0..3 {
            let table = Std.Arrays.MappedOverRange(index -> if index == row { 6 } else { 2 }, 0..3);
            for _ in 1..5 {
                Fact(SearchOnce(table, 3, 4, false, 1) == row, $"Missed row {row}.");
            }
        }
    }

    /// Counts whose answer is certain. If 1 address in 4 matches, θ is 30° and one Grover step makes
    /// a match certain: sin²(3 × 30°) = 1. If 3 in 4 match, θ is 60° and one step makes a match
    /// impossible: sin²(3 × 60°) = 0. The five-row table uses eight addresses, and its three spare
    /// ones must count as rows that do not match.
    @Test()
    operation CountIsRightWhenTheAnswerIsCertain() : Unit {
        for (table, below, power, expected) in [
            ([2, 6, 2, 1], false, 1, 20),
            ([6, 6, 2, 7], false, 1, 0),
            ([6, 2, 5, 7], true, 1, 20),
            ([6, 2, 1, 0, 7], false, 1, 20),
            ([2, 1, 4, 0], false, 2, 0),
            ([7, 5, 6, 5], false, 2, 20)
        ] {
            let good = CountMatches(table, 3, 4, below, power, 20);
            Fact(good == expected, $"Expected {expected} matches in 20 shots of {table}, found {good}.");
        }
    }
}
