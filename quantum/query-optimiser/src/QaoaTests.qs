namespace RealityChecks.QueryOptimiser.Tests {
    import RealityChecks.QueryOptimiser.*;
    import Std.Convert.IntAsDouble;
    import Std.Diagnostics.CheckAllZero;
    import Std.Diagnostics.CheckZero;
    import Std.Diagnostics.Fact;
    import Std.Math.PI;

    // A small score worked out by hand. With yes/no choices x it is
    //     5 + 1·x0 - 2·x1 + 3·x2 + 4·x0·x1 - 6·x1·x2.
    // Replacing each x by (1 - z)/2 gives the ±1 form below, plus a constant of
    //     5 + (1 - 2 + 3)/2 + (4 - 6)/4 = 5.5.
    function Fields() : Double[] { [-1.5, 1.5, 0.0] }
    function Pairs() : (Int, Int)[] { [(0, 1), (1, 2)] }
    function Couplings() : Double[] { [1.0, -1.5] }
    function Constant() : Double { 5.5 }

    /// The score straight from its yes/no form, so the test does not reuse the ±1 form.
    function Score(answer : Int) : Double {
        let x = Std.Arrays.MappedOverRange(i -> IntAsDouble((answer >>> i) &&& 1), 0..2);
        return 5.0 + x[0] - 2.0 * x[1] + 3.0 * x[2] + 4.0 * x[0] * x[1] - 6.0 * x[1] * x[2];
    }

    /// Check the phase of every basis state, not just the differences between them. A control qubit
    /// in |+⟩ picks up the layer's phase. Undoing the expected phase must return it exactly to |0⟩,
    /// which fails for a wrong sign, a factor of two or a wrong constant.
    @Test()
    operation CostLayerGivesEveryAnswerTheRightPhase() : Unit {
        for gamma in [0.37, -1.1, 2.9] {
            for answer in 0..7 {
                use control = Qubit();
                use qubits = Qubit[3];
                ApplyPauliFromInt(PauliX, true, answer, qubits);
                H(control);
                Controlled ApplyCostLayer([control], (gamma, Fields(), Pairs(), Couplings(), qubits));
                R1(gamma * (Score(answer) - Constant()), control);
                H(control);
                Fact(CheckZero(control), $"Answer {answer} has the wrong phase at gamma {gamma}.");
                ApplyPauliFromInt(PauliX, true, answer, qubits);
                Fact(CheckAllZero(qubits), "The cost layer changed the answer.");
                Reset(control);
            }
        }
    }

    /// From |0…0⟩ the mixer must give cos β|0⟩ - i·sin β|1⟩ on every qubit. That state is also
    /// S†·Ry(2β)|0⟩, so undoing those two gates must return exactly |0…0⟩.
    @Test()
    operation MixerActsCorrectlyOnAllZeros() : Unit {
        for beta in [0.3, -0.8, PI() / 4.0, 2.0] {
            use qubits = Qubit[4];
            ApplyMixerLayer(beta, qubits);
            for qubit in qubits {
                S(qubit);
                Ry(-2.0 * beta, qubit);
            }
            Fact(CheckAllZero(qubits), $"The mixer is wrong for beta = {beta}.");
        }
    }

    /// At β = π/2 the mixer flips every qubit, whatever it held.
    @Test()
    operation MixerAtHalfPiFlipsEveryQubit() : Unit {
        use qubits = Qubit[3];
        ApplyPauliFromInt(PauliX, true, 5, qubits);
        ApplyMixerLayer(PI() / 2.0, qubits);
        ApplyPauliFromInt(PauliX, true, 2, qubits);
        Fact(CheckAllZero(qubits), "The mixer did not flip every qubit.");
    }

    /// Depth p must run the layers in the order given, cost before mixer. The reference spells the
    /// two layers out by hand.
    @Test()
    operation LayersRunInOrder() : Unit {
        use qubits = Qubit[3];
        PrepareQaoa([0.4, 0.9], [0.7, 0.2], Fields(), Pairs(), Couplings(), qubits);
        Adjoint ApplyMixerLayer(0.2, qubits);
        Adjoint ApplyCostLayer(0.9, Fields(), Pairs(), Couplings(), qubits);
        Adjoint ApplyMixerLayer(0.7, qubits);
        Adjoint ApplyCostLayer(0.4, Fields(), Pairs(), Couplings(), qubits);
        ApplyToEach(H, qubits);
        Fact(CheckAllZero(qubits), "The layers ran in the wrong order.");
    }

    /// A circuit whose answer is certain, to check the measurement and its order. With no pairs, one
    /// layer at γ·field = ±π/4 and β = -π/4 steers each qubit to the value with the lower energy.
    @Test()
    operation SampleReturnsTheOnlyPossibleAnswer() : Unit {
        for _ in 1..10 {
            let results = SampleQaoa([PI() / 4.0], [-PI() / 4.0], [1.0, -1.0, -1.0, 1.0], [], []);
            Fact(results == [One, Zero, Zero, One], $"Expected 1001 but measured {results}.");
        }
    }
}
