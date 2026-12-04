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
}
