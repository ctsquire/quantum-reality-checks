namespace RealityChecks.Shared {
    import Std.Arrays.*;
    import Std.Canon.ApplyPauliFromInt;
    import Std.Convert.IntAsBoolArray;
    import Std.Convert.ResultArrayAsInt;
    import Std.Diagnostics.Fact;
    import Std.Math.BitSizeI;
    import Std.Measurement.MeasureInteger;
    import Std.ResourceEstimation.*;
    import Std.TableLookup.Select;

    function CheckLookupShape(table : Int[], addressBits : Int, valueBits : Int) : Unit {
        Fact(Length(table) > 0, "A lookup needs at least one row.");
        Fact(addressBits == BitSizeI(Length(table) - 1), "Use the minimum address width.");
        Fact(valueBits >= 1 and valueBits <= 63, "Use 1 to 63 unsigned value bits.");
        for value in table {
            Fact(value >= 0 and BitSizeI(value) <= valueBits, "Value does not fit the target.");
        }
    }

    /// Read a row into a clean target. Bit zero is first in each register.
    /// Extra addresses past the last row read zero. The adjoint clears the loaded target.
    operation LoadTable(table : Int[], address : Qubit[], target : Qubit[]) : Unit is Adj {
        let width = Length(target);
        CheckLookupShape(table, Length(address), width);
        let words = Mapped(value -> IntAsBoolArray(value, width), table);
        let padded = Padded(-(1 <<< Length(address)), [false, size = width], words);
        Select(padded, address, target);
    }

    /// Estimator-only counterpart of LoadTable. Charge one logical measurement step.
    operation LoadTableFree(table : Int[], address : Qubit[], target : Qubit[]) : Unit is Adj {
        CheckLookupShape(table, Length(address), Length(target));
        ChargeFreeRead(address, target);
    }

    /// The charge for one free read. It depends on no table, so it works at any address width.
    operation ChargeFreeRead(address : Qubit[], target : Qubit[]) : Unit is Adj {
        AccountForEstimates([MeasurementCount(1)], PSSPCLayout(), address + target);
    }

    /// Read a row the "select-swap" way, use its value, then clear it. Needs far fewer costly gates
    /// than LoadTable on a big table, in exchange for far more qubits.
    ///
    /// The table is cut into blocks of 2^swapBits rows. The high address bits pick a block, and the
    /// whole block is loaded side by side. The low bits then swap the wanted row to the front, where
    /// `act` can use it. `act` may use the value to control other qubits but must not change it.
    ///
    /// Clearing measures every loaded qubit, which costs no T gates. That leaves a known sign error on
    /// some rows, and a much cheaper lookup removes it. The qubits are free again before then.
    /// Low, Kliuchnikov & Schaeffer (arXiv:1812.00954, section 2) and Berry et al. (arXiv:1902.02134,
    /// Appendices B and C).
    operation WithSwapRead(
        table : Int[],
        swapBits : Int,
        valueBits : Int,
        address : Qubit[],
        act : Qubit[] => Unit is Adj
    ) : Unit is Adj {
        body (...) {
            CheckLookupShape(table, Length(address), valueBits);
            Fact(swapBits >= 0 and swapBits <= Length(address), "Swap on 0 to all address bits.");
            let rows = Padded(-(1 <<< Length(address)), 0, table);
            let outcomes = {
                use words = Qubit[valueBits * (1 <<< swapBits)];
                let words = Chunks(valueBits, words);
                Select(BlockContents(rows, 1 <<< swapBits, valueBits), address[swapBits...], Flattened(words));
                for (bit, near, far) in SwapSchedule(swapBits) {
                    for (a, b) in Zipped(words[near], words[far]) {
                        Controlled SWAP([address[bit]], (a, b));
                    }
                }
                act(words[0]);
                ForEach(word => ResultArrayAsInt(ForEach(MResetX, word)), words)
            };
            FlipSigns(SignErrors(rows, swapBits, outcomes), address);
        }
        adjoint (...) {
            WithSwapRead(table, swapBits, valueBits, address, Adjoint act);
        }
    }

    /// Every swap that brings the wanted word to the front, in order: the address bit that controls
    /// it and the two word positions. It takes 2^swapBits - 1 swaps of whole words.
    function SwapSchedule(swapBits : Int) : (Int, Int, Int)[] {
        mutable schedule = [];
        for bit in swapBits - 1..-1..0 {
            for near in 0..(1 <<< bit) - 1 {
                schedule += [(bit, near, near + (1 <<< bit))];
            }
        }
        return schedule;
    }

    /// The bits of each block of rows, side by side.
    function BlockContents(rows : Int[], blockRows : Int, valueBits : Int) : Bool[][] {
        Mapped(block -> Flattened(Mapped(value -> IntAsBoolArray(value, valueBits), block)), Chunks(blockRows, rows))
    }

    /// Measuring a qubit that held 1 on some row, and getting One, flips the sign of that row. For
    /// each address, say whether an odd number of such flips happened.
    function SignErrors(rows : Int[], swapBits : Int, outcomes : Int[]) : Bool[] {
        let blockRows = 1 <<< swapBits;
        let schedule = SwapSchedule(swapBits);
        // For each low address, which measured word ended up holding each row of the block.
        mutable masks = [];
        for low in 0..blockRows - 1 {
            mutable order = MappedOverRange(index -> index, 0..blockRows - 1);
            for (bit, near, far) in schedule {
                if (low &&& (1 <<< bit)) != 0 {
                    let moved = order[near];
                    order w/= near <- order[far];
                    order w/= far <- moved;
                }
            }
            mutable mask = [0, size = blockRows];
            for position in 0..blockRows - 1 {
                mask w/= order[position] <- outcomes[position];
            }
            masks += [mask];
        }
        mutable errors = [];
        for block in Chunks(blockRows, rows) {
            for mask in masks {
                mutable overlap = 0;
                for index in 0..blockRows - 1 {
                    overlap ^^^= mask[index] &&& block[index];
                }
                errors += [IsOddParity(overlap)];
            }
        }
        return errors;
    }

    /// Whether a 63-bit unsigned number has an odd number of ones.
    function IsOddParity(number : Int) : Bool {
        mutable folded = number;
        for shift in [32, 16, 8, 4, 2, 1] {
            folded ^^^= folded >>> shift;
        }
        return (folded &&& 1) == 1;
    }

    /// Flip the sign of every address listed as true. The standard library clears a one-bit lookup by
    /// measuring it and fixing the signs. A qubit in |−⟩ always measures One, so only the fix is left.
    operation FlipSigns(flips : Bool[], address : Qubit[]) : Unit {
        use minus = Qubit();
        X(minus);
        H(minus);
        Adjoint Select(Mapped(flip -> [flip], flips), address, [minus]);
    }

    /// Simulator entry point for a single classical address.
    operation ReadTableRow(table : Int[], row : Int, valueBits : Int) : Int {
        Fact(row >= 0 and row < Length(table), "Row outside table.");
        use address = Qubit[BitSizeI(Length(table) - 1)];
        use target = Qubit[valueBits];
        within {
            ApplyPauliFromInt(PauliX, true, row, address);
        } apply {
            LoadTable(table, address, target);
        }
        return MeasureInteger(target);
    }

    /// Count exactly one forward lookup, including its registers.
    operation EstimateTableLoad(table : Int[], valueBits : Int, free : Bool) : Unit {
        use address = Qubit[BitSizeI(Length(table) - 1)];
        use target = Qubit[valueBits];
        if free {
            LoadTableFree(table, address, target);
        } else {
            LoadTable(table, address, target);
        }
    }
}
