import numpy as np
import pytest

from rbd.ad_bootstrap import diagnose, fitted_cdf


def test_repeat_weibull_experiment():
    from reliability.Fitters import Fit_Weibull_2P

    rng = np.random.default_rng(42)
    for n, expected in [(10, 50), (30, 27), (100, 7)]:
        old = new = 0
        for _ in range(50):
            x = 300 * rng.weibull(3, n)
            fit = Fit_Weibull_2P(failures=x, method="MLE", show_probability_plot=False,
                                 print_results=False)
            result = diagnose("weibull", fit.AD, x, None)
            assert result["ad_replicates"] == 1000
            old += int(fit.AD > 0.752)
            new += int(result["ad_warn"])
        print(n, old, new)
        assert abs(old - expected) <= 2
        assert new <= 8


@pytest.mark.parametrize("family", ["normal", "lognormal", "weibull", "exponential"])
def test_refit_matches_library(family):
    from reliability import Fitters
    from rbd.ad_bootstrap import reference

    cls = dict(normal=Fitters.Fit_Normal_2P, lognormal=Fitters.Fit_Lognormal_2P,
               exponential=Fitters.Fit_Exponential_1P, weibull=Fitters.Fit_Weibull_2P)[family]
    x = np.array([3., 6., 8., 10., 14., 21., 22., 28.])
    fit = cls(failures=x, method="MLE", show_probability_plot=False, print_results=False)
    np.testing.assert_allclose(fitted_cdf(family, x[None, :])[0],
                               fit.distribution.CDF(xvals=x, show_plot=False), atol=1e-4)
    stats = reference(family, len(x))
    assert diagnose(family, max(stats)+1, x, [])["ad_warn"]
    assert diagnose(family, 0, x, [])["ad_p"] == 1


def test_censored_and_complete():
    from rbd.engine import fit_best

    x = [3, 6, 8, 10, 14, 21, 22, 28]
    _, table, warn = fit_best(x, [31])
    assert not warn and all(t.ad_reason and t.ad_p is None for t in table)
    _, table, warn = fit_best(x)
    assert all(t.ad_p is not None for t in table)
    assert warn == (table[0].ad_p < .05)
    assert diagnose("normal", 2, [1, 2, 3], None)["ad_reason"]


def test_bimodal_sample_triggers_warning_in_bco():
    from rbd.bco import block_inputs

    block = dict(name="A", model_type="non_repairable",
                 ttf=list(range(1, 31)) + list(range(500, 530)))
    row = block_inputs([block])[0]
    assert row["ad_warn"] and row["ad_p"] < .05
    assert row["ad_replicates"] == 1000
