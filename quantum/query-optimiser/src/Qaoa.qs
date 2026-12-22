/// QAOA, the Quantum Approximate Optimisation Algorithm, for any score made of single yes/no
/// choices and pairs of choices.
///
/// The score is given in its ±1 form: energy = Σ fields[i]·z[i] + Σ couplings[k]·z[a]·z[b], where
/// pairs[k] = (a, b), and z is +1 for a qubit that reads 0 and -1 for one that reads 1. A constant
/// added to the score only turns the whole state by one common phase, which no measurement can see,
/// so it is left out.
namespace RealityChecks.QueryOptimiser {
    import Shared.RealityChecks.Shared.PrepareUniformSuperposition;
    import Std.Canon.ApplyToEachCA;
    import Std.Diagnostics.Fact;
    import Std.Measurement.MResetEachZ;

    /// The cost layer: give each basis state the phase e^(-i·gamma·energy).
    ///
    /// Rz(θ) is e^(-iθZ/2) and Rzz(θ) is e^(-iθZZ/2), so each angle is twice gamma times its weight.
    /// The rotations may run in any order. Listing pairs that share no qubit next to each other
    /// lets the hardware run them side by side.
    operation ApplyCostLayer(
        gamma : Double,
        fields : Double[],
        pairs : (Int, Int)[],
        couplings : Double[],
        qubits : Qubit[]
    ) : Unit is Adj + Ctl {
        Fact(Length(fields) == Length(qubits), "Give one field per qubit.");
        Fact(Length(pairs) == Length(couplings), "Give one coupling per pair.");
        for index in 0..Length(pairs) - 1 {
            let (a, b) = pairs[index];
            Rzz(2.0 * gamma * couplings[index], qubits[a], qubits[b]);
        }
        for index in 0..Length(fields) - 1 {
            Rz(2.0 * gamma * fields[index], qubits[index]);
        }
    }

    /// The mixer layer: e^(-i·beta·X) on every qubit, which moves between answers. Rx(θ) is
    /// e^(-iθX/2), so the angle is twice beta.
    operation ApplyMixerLayer(beta : Double, qubits : Qubit[]) : Unit is Adj + Ctl {
        ApplyToEachCA(Rx(2.0 * beta, _), qubits);
    }

    /// The whole circuit without its measurement: every answer at once, then one cost layer and one
    /// mixer layer for each pair of angles. The number of pairs is the depth, p.
    operation PrepareQaoa(
        gammas : Double[],
        betas : Double[],
        fields : Double[],
        pairs : (Int, Int)[],
        couplings : Double[],
        qubits : Qubit[]
    ) : Unit is Adj + Ctl {
        Fact(Length(gammas) == Length(betas), "Give one gamma and one beta per layer.");
        PrepareUniformSuperposition(qubits);
        for layer in 0..Length(gammas) - 1 {
            ApplyCostLayer(gammas[layer], fields, pairs, couplings, qubits);
            ApplyMixerLayer(betas[layer], qubits);
        }
    }

    /// Run the circuit once and measure one answer. Result i is choice i.
    operation SampleQaoa(
        gammas : Double[],
        betas : Double[],
        fields : Double[],
        pairs : (Int, Int)[],
        couplings : Double[]
    ) : Result[] {
        use qubits = Qubit[Length(fields)];
        PrepareQaoa(gammas, betas, fields, pairs, couplings, qubits);
        return MResetEachZ(qubits);
    }
}
