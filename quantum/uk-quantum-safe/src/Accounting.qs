/// Hands published totals to the QDK resource estimator. No quantum algorithm is implemented here:
/// the only operation holds some qubits and declares a number of gates.
namespace RealityChecks.UkQuantumSafe {
    import Std.Diagnostics.Fact;
    import Std.ResourceEstimation.*;

    /// The totals as labelled entries for `AccountForEstimates`.
    function PublishedEntries(tGates : Int, cczGates : Int) : (Int, Int)[] {
        Fact(tGates >= 0 and cczGates >= 0, "Gate counts cannot be negative.");
        [TCount(tGates), CczCount(cczGates)]
    }

    /// Resource estimation only: charge for a published number of logical qubits and gates.
    ///
    /// This is Microsoft's own method for sizing an operation whose costs were worked out elsewhere.
    /// On a simulator it does nothing to the qubits.
    operation AccountForPublishedTotals(logicalQubits : Int, tGates : Int, cczGates : Int) : Unit {
        Fact(logicalQubits > 0, "At least one logical qubit is needed.");
        use qubits = Qubit[logicalQubits];
        AccountForEstimates(PublishedEntries(tGates, cczGates), PSSPCLayout(), qubits);
    }
}
