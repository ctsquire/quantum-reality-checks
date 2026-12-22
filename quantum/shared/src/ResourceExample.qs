namespace RealityChecks.Shared {
    import Std.Math.BitSizeI;

    /// One Grover step over a whole table: read every row, flip the sign of rows whose top value
    /// bit is set, clear the read and reflect. Used to size the shared cost model; the
    /// data-warehouse experiment builds the full filter.
    operation TopBitGroverStep(
        load : (Qubit[], Qubit[]) => Unit is Adj,
        addressBits : Int,
        valueBits : Int
    ) : Unit {
        let markTopBit = (address, flag) => {
            use target = Qubit[valueBits];
            within {
                load(address, target);
            } apply {
                CNOT(target[valueBits - 1], flag);
            }
        };
        use address = Qubit[addressBits];
        GroverStep(PrepareUniformSuperposition, markTopBit, address);
    }

    /// Resource estimation only: the step with a real table read.
    operation EstimateCostedStep(table : Int[], valueBits : Int) : Unit {
        TopBitGroverStep(LoadTable(table, _, _), BitSizeI(Length(table) - 1), valueBits);
    }

    /// Resource estimation only: the step with free reads. It needs no table, so tables of any
    /// size can be counted directly.
    operation EstimateFreeStep(addressBits : Int, valueBits : Int) : Unit {
        TopBitGroverStep(ChargeFreeRead, addressBits, valueBits);
    }
}
