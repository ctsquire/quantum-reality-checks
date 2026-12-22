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
    /// every helper qubit is clean. Rows past the end of the five-row table must never match.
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
            use address = Qubit[BitSizeI(Length(table) - 1)];
            PrepareUniformSuperposition(address);
            FlipGoodSign(MarkMatchingRows(LoadTable(table, _, _), 3, bound, false, _, _), address);
            FlipListedRows(matches, address);
            Adjoint PrepareUniformSuperposition(address);
            Fact(CheckAllZero(address), $"Wrong rows flipped for bound {bound}.");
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
}
