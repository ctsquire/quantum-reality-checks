namespace RealityChecks.Shared {
    import Std.Arrays.Padded;
    import Std.Canon.ApplyPauliFromInt;
    import Std.Convert.IntAsBoolArray;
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
        let words = Std.Arrays.Mapped(value -> IntAsBoolArray(value, width), table);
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
