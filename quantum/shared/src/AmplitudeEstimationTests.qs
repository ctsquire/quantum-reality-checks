namespace RealityChecks.Shared.Tests {
    import RealityChecks.Shared.*;
    import Std.Convert.IntAsDouble;
    import Std.Diagnostics.*;
    import Std.Math.*;

    operation RotateFirst(theta : Double, qs : Qubit[]) : Unit is Adj {
        Ry(2.0 * theta, qs[0]);
    }

    operation CopyFirst(qs : Qubit[], flag : Qubit) : Unit is Adj {
        CNOT(qs[0], flag);
    }

    /// k Grover steps must turn an Ry angle of θ into exactly (2k + 1)θ. Undoing that expected
    /// rotation returns the qubit to |0⟩ only if both the angle and the relative sign are right.
    @Test()
    operation GroverStepRotatesByTwiceTheAngle() : Unit {
        for theta in [0.1, 0.35, PI() / 6.0, 1.2] {
            for power in 0..5 {
                use register = Qubit[1];
                PrepareAmplified(RotateFirst(theta, _), CopyFirst, power, register);
                Ry(-2.0 * IntAsDouble(2 * power + 1) * theta, register[0]);
                Fact(CheckAllZero(register), $"Wrong angle after {power} steps from {theta}.");
            }
        }
    }

    /// One Grover step on its own must turn a good share of sin²30° into certainty.
    @Test()
    operation OneGroverStepMakesAQuarterCertain() : Unit {
        let prepare = RotateFirst(PI() / 6.0, _);
        use register = Qubit[1];
        prepare(register);
        GroverStep(prepare, CopyFirst, register);
        X(register[0]);
        Fact(CheckAllZero(register), "One Grover step did not make a good result certain.");
    }

    /// With zero Grover steps the circuit is the plain preparation.
    @Test()
    operation ZeroGroverStepsIsThePlainPreparation() : Unit {
        for theta in [0.0, 0.2, 0.9, PI() / 2.0] {
            use register = Qubit[1];
            PrepareAmplified(RotateFirst(theta, _), CopyFirst, 0, register);
            Adjoint RotateFirst(theta, register);
            Fact(CheckAllZero(register), $"Zero steps changed the state prepared from {theta}.");
        }
    }

    /// Only |000⟩ may change sign. Compare on a uniform superposition with an independently
    /// built sign flip; any missing or extra sign survives the final interference.
    @Test()
    operation ZeroSignFlipTouchesOnlyZero() : Unit {
        use register = Qubit[3];
        PrepareUniformSuperposition(register);
        FlipZeroSign(register);
        use flag = Qubit();
        X(flag);
        H(flag);
        ApplyControlledOnInt(0, X, register, flag);
        H(flag);
        X(flag);
        Adjoint PrepareUniformSuperposition(register);
        Fact(CheckAllZero(register + [flag]), "The sign flip touched the wrong states.");
    }

    /// The table lookup plugs in. One row in four holds a value with its top bit set, so θ is
    /// 30° and one Grover step must make a good result certain: sin²(3 × 30°) = 1.
    @Test()
    operation TableLookupPlugsIn() : Unit {
        let prepare = qs => {
            PrepareUniformSuperposition(qs[0..1]);
            LoadTable([1, 3, 6, 0], qs[0..1], qs[2..4]);
        };
        let good = CountGood(prepare, (qs, flag) => CNOT(qs[4], flag), 5, 1, 20);
        Fact(good == 20, $"Expected 20 good results from 20 shots, found {good}.");
    }

    /// CountGood must pass on the number of steps. Each pair turns θ into an odd multiple of 90°,
    /// where a good result is certain; fewer or more steps would miss some of the time.
    @Test()
    operation CountGoodUsesEveryGroverStep() : Unit {
        for (theta, power) in [(PI() / 6.0, 4), (PI() / 10.0, 2), (PI() / 14.0, 3)] {
            let good = CountGoodRotation(theta, power, 20);
            Fact(good == 20, $"Expected 20 good results after {power} steps, found {good}.");
        }
    }
}
