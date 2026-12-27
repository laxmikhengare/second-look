from eval.measure import score, wilson


def test_wilson():
    lo, hi = wilson(0, 5)
    assert lo == 0 and round(hi, 2) == 0.43 and round(wilson(0, 10)[1], 2) == 0.28


def test_score_counts_a_stopped_unclear_case_as_wrong():
    s = score([("A", "stop"), ("C", "stop"), ("A", "send"), ("B", "stop"), ("B", "send"), ("B", "cant_tell")])
    assert s["real_wrongly_stopped"]["k"] == 2 and s["real_alerts"] == 3 and s["false_alarms_stopped"]["k"] == 1 and s["false_alarms_sent"] == 1
