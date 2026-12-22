namespace RealityChecks.Shared {
    import Std.Math.BitSizeI;

    /// One Grover step over a whole table: read every row, flip the sign of rows whose top value
    /// bit is set, clear the read and reflect. Used to size the shared cost model; the
    /// data-warehouse experiment builds the full filter.
    operation EstimateTableGroverStep(table : Int[], valueBits : Int, free : Bool) : Unit {
        let markTopBit = (address, flag) => {
            use target = Qubit[valueBits];
            within {
                if free {
                    LoadTableFree(table, address, target);
                } else {
                    LoadTable(table, address, target);
                }
            } apply {
                CNOT(target[valueBits - 1], flag);
            }
        };
        use address = Qubit[BitSizeI(Length(table) - 1)];
        GroverStep(PrepareUniformSuperposition, markTopBit, address);
    }
}
