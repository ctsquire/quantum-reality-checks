/// Placeholder operation that proves the Q# build-and-test pipeline works.
/// Later issues replace or extend it with the real shared building blocks.
namespace RealityChecks.Shared {
    import Std.Canon.ApplyToEachCA;

    /// # Summary
    /// Turns n qubits that start in |0…0⟩ into the uniform superposition over all 2^n basis
    /// states: every n-bit string has amplitude 1/√(2^n).
    ///
    /// # Description
    /// Applies a Hadamard gate (H) to each qubit. On an empty register it does nothing.
    operation PrepareUniformSuperposition(qubits : Qubit[]) : Unit is Adj + Ctl {
        ApplyToEachCA(H, qubits);
    }
}
