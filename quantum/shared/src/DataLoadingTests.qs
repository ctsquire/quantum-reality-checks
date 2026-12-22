namespace RealityChecks.Shared.Tests {
    import RealityChecks.Shared.*;
    import Std.Arrays.IndexRange;
    import Std.Canon.*;
    import Std.Diagnostics.*;

    @Test()
    operation LookupReadsEveryRow() : Unit {
        for table in [[7], [0, 7, 2, 7, 0], [5, 2, 4, 3, 7, 1, 0, 6],
                      [1, 3, 0, 5, 2, 7, 7, 6, 2, 4, 0, 1, 6, 0, 5, 4]] {
            for row in IndexRange(table) {
                Fact(ReadTableRow(table, row, 3) == table[row], $"Wrong value at row {row}.");
            }
        }
    }

    @Test()
    operation LookupPreservesEverySuperpositionBranch() : Unit {
        let table = [7, 0, 3, 1, 6];
        use address = Qubit[3];
        use target = Qubit[3];
        PrepareUniformSuperposition(address);
        LoadTable(table, address, target);

        // Independently XOR the expected word at each valid address. Any wrong word,
        // including on a padded row, or any relative phase survives the final interference.
        for row in IndexRange(table) {
            ApplyControlledOnInt(row, ApplyPauliFromInt(PauliX, true, table[row], _), address, target);
        }
        Adjoint PrepareUniformSuperposition(address);
        Fact(CheckAllZero(address + target), "Lookup disagrees with the reference on |+>.");
    }

    @Test()
    operation LookupAdjointClearsRegisters() : Unit {
        let table = [0, 7, 3, 4, 6];
        use address = Qubit[3];
        use target = Qubit[3];
        PrepareUniformSuperposition(address);
        LoadTable(table, address, target);
        Adjoint LoadTable(table, address, target);
        Adjoint PrepareUniformSuperposition(address);
        Fact(CheckAllZero(address + target), "Lookup followed by its adjoint left garbage.");
    }

    operation CopyInto(value : Qubit[], target : Qubit[]) : Unit is Adj {
        ApplyToEachA(CNOT, Std.Arrays.Zipped(value, target));
    }

    /// Copy every row out through the swap read, then undo the copy with the ordinary lookup. A
    /// superposition of all rows returns to |0…0⟩ only if the two agree on every row and no sign
    /// error is left. The simulator also stops if any workspace qubit is not clean when released.
    /// Clearing depends on random measurements, so repeat it.
    @Test()
    operation SwapReadAgreesWithTheOrdinaryLookup() : Unit {
        for table in [[5, 0, 7, 2, 6], [5, 2, 4, 3, 7, 1, 0, 6], [6, 1]] {
            let addressBits = Std.Math.BitSizeI(Length(table) - 1);
            for swapBits in 0..addressBits {
                for _ in 1..8 {
                    use address = Qubit[addressBits];
                    use target = Qubit[3];
                    PrepareUniformSuperposition(address);
                    WithSwapRead(table, swapBits, 3, address, CopyInto(_, target));
                    Adjoint LoadTable(table, address, target);
                    Adjoint PrepareUniformSuperposition(address);
                    Fact(CheckAllZero(address + target), $"Swap read is wrong with {swapBits} swap bits.");
                }
            }
        }
    }

    /// The adjoint must undo what was done with the value, not repeat it.
    @Test()
    operation SwapReadAdjointUndoesTheUse() : Unit {
        for _ in 1..8 {
            use address = Qubit[3];
            PrepareUniformSuperposition(address);
            WithSwapRead([5, 2, 4, 3, 7, 1, 0, 6], 2, 3, address, ApplyToEachA(T, _));
            Adjoint WithSwapRead([5, 2, 4, 3, 7, 1, 0, 6], 2, 3, address, ApplyToEachA(T, _));
            Adjoint PrepareUniformSuperposition(address);
            Fact(CheckAllZero(address), "The adjoint did not undo the swap read.");
        }
    }
}
