/// DELIBERATE GUARD CHECK (issue #1): a Q# project with no @Test() callables must make CI fail.
namespace GuardDemo {
    operation DoNothing() : Unit {}
}
