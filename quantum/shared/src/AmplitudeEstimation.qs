/// The quantum half of amplitude estimation without a quantum Fourier transform.
///
/// Every operation takes the same pair of building blocks:
/// - `prepare` turns |0…0⟩ into the state whose "good" share we want to know;
/// - `markGood` flips a flag qubit exactly when the register holds a good value.
/// Any pair works, for example a table lookup followed by a filter.
namespace RealityChecks.Shared {
    import Std.Diagnostics.Fact;

    /// Flip the sign of every good branch and leave the others alone.
    operation FlipGoodSign(
        markGood : (Qubit[], Qubit) => Unit is Adj,
        register : Qubit[]
    ) : Unit is Adj {
        use flag = Qubit();
        within {
            X(flag);
            H(flag);
        } apply {
            markGood(register, flag);
        }
    }

    /// Flip the sign of |0…0⟩ and leave every other basis state alone.
    operation FlipZeroSign(register : Qubit[]) : Unit is Adj {
        Fact(Length(register) > 0, "The register needs at least one qubit.");
        within {
            for qubit in register {
                X(qubit);
            }
        } apply {
            Controlled Z(register[1...], register[0]);
        }
    }

    /// One Grover step. If the good share of the prepared state is sin²θ, k steps turn it into
    /// sin²((2k + 1)θ). The step also multiplies the whole state by −1, which no measurement
    /// can see. It runs `prepare` once forwards and once backwards.
    operation GroverStep(
        prepare : Qubit[] => Unit is Adj,
        markGood : (Qubit[], Qubit) => Unit is Adj,
        register : Qubit[]
    ) : Unit is Adj {
        FlipGoodSign(markGood, register);
        within {
            Adjoint prepare(register);
        } apply {
            FlipZeroSign(register);
        }
    }

    /// Prepare the state, then apply `power` Grover steps.
    operation PrepareAmplified(
        prepare : Qubit[] => Unit is Adj,
        markGood : (Qubit[], Qubit) => Unit is Adj,
        power : Int,
        register : Qubit[]
    ) : Unit is Adj {
        Fact(power >= 0, "The number of Grover steps cannot be negative.");
        prepare(register);
        for _ in 1..power {
            GroverStep(prepare, markGood, register);
        }
    }

    /// Run the amplified circuit `shots` times and count how often the result is good.
    operation CountGood(
        prepare : Qubit[] => Unit is Adj,
        markGood : (Qubit[], Qubit) => Unit is Adj,
        registerSize : Int,
        power : Int,
        shots : Int
    ) : Int {
        mutable good = 0;
        for _ in 1..shots {
            use register = Qubit[registerSize];
            use flag = Qubit();
            PrepareAmplified(prepare, markGood, power, register);
            markGood(register, flag);
            if MResetZ(flag) == One {
                good += 1;
            }
            ResetAll(register);
        }
        return good;
    }

    /// Known-answer example: one qubit whose chance of measuring One is sin²(theta).
    operation CountGoodRotation(theta : Double, power : Int, shots : Int) : Int {
        return CountGood(qs => Ry(2.0 * theta, qs[0]), (qs, flag) => CNOT(qs[0], flag), 1, power, shots);
    }
}
