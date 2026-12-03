/// Q# unit tests for the shared operations. Each `@Test()` callable fails if any check fails.
namespace RealityChecks.Shared.Tests {
    import Std.Diagnostics.CheckAllZero;
    import Std.Diagnostics.Fact;
    import Std.Measurement.MResetX;
    import RealityChecks.Shared.PrepareUniformSuperposition;

    /// The uniform superposition is exactly the state |+⟩ on every qubit, so measuring every
    /// qubit in the X basis must give Zero with certainty. Any wrong amplitude or relative phase
    /// would give One some of the time, and the check covers registers of 1 to 6 qubits.
    @Test()
    operation UniformSuperpositionIsPlusOnEveryQubit() : Unit {
        for n in 1..6 {
            use qubits = Qubit[n];
            PrepareUniformSuperposition(qubits);
            for index in 0..n - 1 {
                Fact(MResetX(qubits[index]) == Zero, $"n = {n}: qubit {index} is not in |+⟩.");
            }
        }
    }

    /// Undoing the preparation must return every qubit to |0⟩.
    @Test()
    operation UniformSuperpositionAdjointReturnsToZero() : Unit {
        for n in 0..6 {
            use qubits = Qubit[n];
            PrepareUniformSuperposition(qubits);
            Adjoint PrepareUniformSuperposition(qubits);
            Fact(CheckAllZero(qubits), $"n = {n}: the adjoint did not undo the preparation.");
        }
    }

    /// When the control qubit is |0⟩ the controlled version must leave the register alone.
    @Test()
    operation UniformSuperpositionRespectsControl() : Unit {
        use control = Qubit();
        use qubits = Qubit[3];
        Controlled PrepareUniformSuperposition([control], qubits);
        Fact(CheckAllZero(qubits), "The controlled preparation acted with its control off.");
    }
}
