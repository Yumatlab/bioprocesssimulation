"""The E. coli model with MATLAB's arithmetic put back where 3.1.0 and 3.2.0 fixed it.

The reference tests compare this model with a run of the MATLAB original.
They verify the *translation*, and the translation reproduces MATLAB's errors
to the bit — so a fix of such an error changes exactly the numbers the
comparison checks. Loosening the tolerances would hide an index slip of the
very size the test is there to find. Instead, each fix of 3.1.0 that changes
the reference run lives in a method of its own, and this class overrides
that method with the original arithmetic. Everything else is the shipped
model, so a translation error anywhere else still shows at the old
tolerances, and `tools/verification_record.py` measures the record of 3.0.1
from this class to the digit.

Each override names its entry in FEHLER.md (F-37 is fixed in 3.2.0, the
others in 3.1.0). A fix that leaves the reference
run unchanged (F-04, F-05, F-07, F-08, F-10) needs none.

Not registered: `get_organism("escherichia_coli")` stays the shipped model.
"""

from biofermentation.core.state import SimulationState
from biofermentation.organisms.escherichia_coli.model import EscherichiaColi


def matlab_lag(current_value: float, previous_value: float, tau: float, dt: float) -> float:
    """Additional_functions/meas_transfer_function.m, with dt passed in hours.

    MATLAB divides by 3600 to get from seconds to hours, but dt already is in
    hours: a step closes dt/3600/tau = 2.6e-09 of the gap (F-02).
    """
    T = dt / 3600
    return previous_value + (T / tau) * (current_value - previous_value)


class MatlabEscherichiaColi(EscherichiaColi):
    def _measurements(self, state: SimulationState, prev: int, i: int) -> None:
        """F-02: the measured series stand still at their initial values."""
        p, v, dt = state.p, state.v, state.dt
        v.pHLm[i] = matlab_lag(v.pHL[prev], v.pHLm[prev], p.taupHL, dt)
        v.pO2m[i] = matlab_lag(v.pO2[prev], v.pO2m[prev], p.taupO2, dt)
        v.thetaLm[i] = matlab_lag(v.thetaL[prev], v.thetaLm[prev], p.tauthetaL, dt)
        v.cS1Lm[i] = matlab_lag(v.cS1L[prev], v.cS1Lm[prev], p.taucS1L, dt)

    def _transfer_capacities(self, state: SimulationState, prev: int, i: int) -> None:
        """F-03: both read at idx - 1, one line after computing idx."""
        p, v, a = state.p, state.v, state.a
        v.QCO2max[i] = v.QO2max[prev] * p.MCO2 / p.MO2
        v.OTRmax[i] = v.kLa[prev] * a.cOLmax

    def _oxygen_exchange(self, state: SimulationState, prev: int):
        """F-37: the oxygen balance gets OTR and OUR of the step before, as constants."""
        return None
