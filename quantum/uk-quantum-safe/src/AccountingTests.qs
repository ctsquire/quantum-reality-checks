/// Q# code cannot read the estimator's own tally, so these check everything up to that point: the
/// entries handed over, and the wrapper running. `tests/test_uk_common_hardware.py` then checks the
/// tally itself for every published row.
namespace RealityChecks.UkQuantumSafe.Tests {
    import Std.Diagnostics.*;
    import Std.ResourceEstimation.*;
    import RealityChecks.UkQuantumSafe.*;

    @Test()
    operation EntriesHoldExactlyTheCountsSupplied() : Unit {
        // The largest count in the dataset is 126 billion, too big for a 32-bit number.
        for (tGates, cczGates) in [(0, 1), (1, 0), (7387343749, 0), (0, 126000000000), (3, 5)] {
            let entries = PublishedEntries(tGates, cczGates);
            Fact(Length(entries) == 2, "Only T and CCZ gates should be declared.");
            Fact(entries[0] == TCount(tGates), $"T count changed: {entries[0]}");
            Fact(entries[1] == CczCount(cczGates), $"CCZ count changed: {entries[1]}");
        }
    }

    @Test()
    operation TAndCczCountsKeepDifferentLabels() : Unit {
        let (tLabel, _) = PublishedEntries(1, 1)[0];
        let (cczLabel, _) = PublishedEntries(1, 1)[1];
        Fact(tLabel != cczLabel, "T gates and CCZ gates share a label.");
    }

    @Test()
    operation WrapperHoldsExactlyTheQubitsSupplied() : Unit {
        for logicalQubits in [1, 7, 6189] {
            StartCountingQubits();
            AccountForPublishedTotals(logicalQubits, 3, 5);
            let held = StopCountingQubits();
            Fact(held == logicalQubits, $"Asked for {logicalQubits} qubits, held {held}.");
        }
    }

    @Test()
    operation WrapperPerformsNoGates() : Unit {
        // The declared gates are only bookkeeping: the simulator must not run any.
        StartCountingOperation(CCNOT);
        StartCountingOperation(T);
        AccountForPublishedTotals(4, 3, 5);
        Fact(StopCountingOperation(CCNOT) == 0, "A CCNOT gate ran.");
        Fact(StopCountingOperation(T) == 0, "A T gate ran.");
    }
}
