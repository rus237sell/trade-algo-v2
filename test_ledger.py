"""Unit tests for ledger.py — expectancy, drawdown, and streak stats.

Run: python -m unittest test_ledger -v
All expected values are hand-computed from the fixture P&Ls.
"""
import unittest

from ledger import parse_lines, summarize


def exits(pnls, **kw):
    return [{"event": "exit", "est_pnl": p, **kw} for p in pnls]


class TestPathStats(unittest.TestCase):
    def test_empty(self):
        s = summarize([])
        self.assertEqual(s["exits"], 0)
        self.assertEqual(s["max_drawdown"], 0.0)
        self.assertEqual(s["current_drawdown"], 0.0)
        self.assertEqual(s["longest_win_streak"], 0)
        self.assertEqual(s["longest_loss_streak"], 0)
        self.assertEqual(s["current_streak"], 0)
        self.assertIsNone(s["profit_factor"])

    def test_drawdown_and_recovery(self):
        # cum: 100, 50, -30, 170, 140 ; peaks: 100,100,100,170,170
        s = summarize(exits([100, -50, -80, 200, -30]))
        self.assertEqual(s["net"], 140.0)
        self.assertEqual(s["max_drawdown"], 130.0)
        self.assertEqual(s["current_drawdown"], 30.0)
        self.assertEqual(s["expectancy"], 28.0)
        self.assertEqual(s["profit_factor"], 1.88)  # 300 / 160

    def test_all_wins_no_drawdown(self):
        s = summarize(exits([10, 20, 30]))
        self.assertEqual(s["max_drawdown"], 0.0)
        self.assertEqual(s["current_drawdown"], 0.0)
        self.assertEqual(s["longest_win_streak"], 3)
        self.assertEqual(s["current_streak"], 3)
        self.assertIsNone(s["profit_factor"])  # no losses: never inf

    def test_drawdown_from_zero_peak(self):
        # Losses before any profit draw down from the 0 starting peak.
        s = summarize(exits([-40, -60, 25]))
        self.assertEqual(s["max_drawdown"], 100.0)
        self.assertEqual(s["current_drawdown"], 75.0)
        self.assertEqual(s["longest_loss_streak"], 2)
        self.assertEqual(s["current_streak"], 1)

    def test_streaks_and_breakeven_break(self):
        s = summarize(exits([5, 5, -1, -2, -3, 0, -7]))
        self.assertEqual(s["longest_win_streak"], 2)
        self.assertEqual(s["longest_loss_streak"], 3)
        self.assertEqual(s["current_streak"], -1)  # breakeven broke the run
        self.assertEqual(s["breakeven"], 1)

    def test_same_net_different_path(self):
        # The point of v2.10: identical net/expectancy, different risk.
        grind = summarize(exits([10, 10, 10, 10]))
        hole = summarize(exits([100, -90, 20, 10]))
        self.assertEqual(grind["net"], hole["net"])
        self.assertEqual(grind["max_drawdown"], 0.0)
        self.assertEqual(hole["max_drawdown"], 90.0)


class TestSummarize(unittest.TestCase):
    def test_entries_unpriced_recovered(self):
        recs = ([{"event": "entry"}, {"event": "entry"}]
                + exits([50], recovered=True)
                + [{"event": "exit"}, {"event": "exit", "est_pnl": "x"}]
                + exits([-20]))
        s = summarize(recs)
        self.assertEqual(s["entries"], 2)
        self.assertEqual(s["exits"], 2)
        self.assertEqual(s["unpriced_exits"], 2)
        self.assertEqual(s["recovered_exits"], 1)
        self.assertEqual(s["net"], 30.0)

    def test_by_reason_and_symbol_carry_path_stats(self):
        recs = (exits([100, -40], reason="atr-stop", symbol="QQQ")
                + exits([-10, -10], reason="atr-target", symbol="SPY"))
        s = summarize(recs)
        self.assertEqual(s["by_symbol"]["QQQ"]["max_drawdown"], 40.0)
        self.assertEqual(s["by_symbol"]["SPY"]["max_drawdown"], 20.0)
        self.assertEqual(s["by_symbol"]["SPY"]["current_streak"], -2)
        self.assertEqual(s["by_reason"]["atr-stop"]["net"], 60.0)

    def test_parse_lines_skips_corrupt(self):
        lines = ['{"event": "entry"}', "", "{bad json", "[1,2]",
                 '{"event": "exit", "est_pnl": 5}']
        recs = parse_lines(lines)
        self.assertEqual(len(recs), 2)  # list payload is not a record
        self.assertEqual(summarize(recs)["net"], 5.0)


def day_exits(day, pnls, **kw):
    return [{"event": "exit", "est_pnl": p,
             "time": f"{day}T10:00:00-04:00", **kw} for p in pnls]


class TestByDay(unittest.TestCase):
    def test_empty_has_no_days(self):
        s = summarize([])
        self.assertEqual(s["by_day"], {})
        self.assertEqual(s["days"]["trading_days"], 0)
        self.assertIsNone(s["days"]["win_day_rate"])
        self.assertIsNone(s["days"]["avg_day_net"])
        self.assertIsNone(s["days"]["best_day"])
        self.assertIsNone(s["days"]["worst_day"])
        self.assertEqual(s["undated_exits"], 0)

    def test_day_buckets_and_aggregates(self):
        recs = (day_exits("2026-10-05", [100, -40])      # net +60
                + day_exits("2026-10-06", [-200, -100])  # net -300
                + day_exits("2026-10-07", [25, -25]))    # net 0
        recs.insert(0, {"event": "entry", "time": "2026-10-05T09:45:00-04:00"})
        recs.insert(1, {"event": "entry", "time": "2026-10-05T09:50:00-04:00"})
        s = summarize(recs)
        self.assertEqual(list(s["by_day"]),
                         ["2026-10-05", "2026-10-06", "2026-10-07"])
        self.assertEqual(s["by_day"]["2026-10-05"]["net"], 60.0)
        self.assertEqual(s["by_day"]["2026-10-05"]["entries"], 2)
        self.assertEqual(s["by_day"]["2026-10-06"]["entries"], 0)
        self.assertEqual(s["by_day"]["2026-10-06"]["max_drawdown"], 300.0)
        d = s["days"]
        self.assertEqual(d["trading_days"], 3)
        self.assertEqual(d["winning_days"], 1)
        self.assertEqual(d["losing_days"], 1)
        self.assertEqual(d["breakeven_days"], 1)
        self.assertAlmostEqual(d["win_day_rate"], 1 / 3)
        self.assertEqual(d["avg_day_net"], -80.0)  # (60 - 300 + 0) / 3
        self.assertEqual(d["best_day"], {"date": "2026-10-05", "net": 60.0})
        self.assertEqual(d["worst_day"], {"date": "2026-10-06", "net": -300.0})
        self.assertEqual(s["net"], -240.0)  # day nets sum to overall net

    def test_guard_days_use_final_net_and_overrides(self):
        recs = (day_exits("2026-10-05", [300, 250])     # +550: target day
                + day_exits("2026-10-06", [-600, -500])  # -1100: loss day
                + day_exits("2026-10-07", [499]))        # just under target
        d = summarize(recs)["days"]
        self.assertEqual(d["target_days"], 1)
        self.assertEqual(d["loss_limit_days"], 1)
        # Custom thresholds re-judge the same days.
        d2 = summarize(recs, guard_target=400.0,
                       guard_max_loss=-400.0)["days"]
        self.assertEqual(d2["target_days"], 2)
        self.assertEqual(d2["loss_limit_days"], 1)

    def test_undated_exits_count_overall_but_not_by_day(self):
        recs = (day_exits("2026-10-05", [10])
                + exits([20])                            # no time at all
                + [{"event": "exit", "est_pnl": 30, "time": "garbage"}])
        s = summarize(recs)
        self.assertEqual(s["exits"], 3)
        self.assertEqual(s["net"], 60.0)
        self.assertEqual(s["undated_exits"], 2)
        self.assertEqual(s["days"]["trading_days"], 1)
        self.assertEqual(s["by_day"]["2026-10-05"]["net"], 10.0)

    def test_best_day_tie_goes_to_earliest_date(self):
        # Inserted newest first on purpose: bucketing sorts by date.
        recs = (day_exits("2026-10-07", [50])
                + day_exits("2026-10-05", [50]))
        d = summarize(recs)["days"]
        self.assertEqual(d["best_day"], {"date": "2026-10-05", "net": 50.0})
        self.assertEqual(d["worst_day"], {"date": "2026-10-05", "net": 50.0})

    def test_entry_only_day_is_not_a_trading_day(self):
        recs = [{"event": "entry", "time": "2026-10-05T09:45:00-04:00"}]
        s = summarize(recs)
        self.assertEqual(s["entries"], 1)
        self.assertEqual(s["by_day"], {})
        self.assertEqual(s["days"]["trading_days"], 0)


def hour_exits(hour, pnls, day="2026-10-05", **kw):
    return [{"event": "exit", "est_pnl": p,
             "time": f"{day}T{hour}:15:00-04:00", **kw} for p in pnls]


class TestByHour(unittest.TestCase):
    def test_empty_has_no_hours(self):
        s = summarize([])
        self.assertEqual(s["by_hour"], {})
        self.assertEqual(s["untimed_exits"], 0)

    def test_hour_buckets_sort_in_session_order(self):
        # Inserted latest first on purpose: buckets sort by hour.
        recs = (hour_exits("15", [30])
                + hour_exits("09", [100, -40])
                + hour_exits("11", [-10]))
        s = summarize(recs)
        self.assertEqual(list(s["by_hour"]), ["09", "11", "15"])
        self.assertEqual(s["by_hour"]["09"]["net"], 60.0)
        self.assertEqual(s["by_hour"]["09"]["exits"], 2)
        self.assertEqual(s["by_hour"]["11"]["net"], -10.0)
        self.assertEqual(s["by_hour"]["15"]["expectancy"], 30.0)
        self.assertEqual(s["net"], 80.0)  # hour nets sum to overall net

    def test_hour_buckets_carry_path_stats(self):
        s = summarize(hour_exits("10", [100, -40, -20]))
        h = s["by_hour"]["10"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_untimed_exits_count_overall_but_not_by_hour(self):
        recs = (hour_exits("09", [10])
                + exits([20])  # no time at all: undated and untimed
                + [{"event": "exit", "est_pnl": 30,
                    "time": "2026-10-05"}])  # date only: dated, untimed
        s = summarize(recs)
        self.assertEqual(s["exits"], 3)
        self.assertEqual(s["net"], 60.0)
        self.assertEqual(s["untimed_exits"], 2)
        self.assertEqual(s["undated_exits"], 1)
        self.assertEqual(list(s["by_hour"]), ["09"])
        self.assertEqual(s["by_hour"]["09"]["net"], 10.0)
        # The date-only exit still lands in its day bucket.
        self.assertEqual(s["by_day"]["2026-10-05"]["net"], 40.0)

    def test_malformed_hours_are_untimed(self):
        recs = ([{"event": "exit", "est_pnl": 5, "time": t}
                 for t in ("2026-10-05T24:00:00-04:00",
                           "2026-10-05T9x:00:00-04:00",
                           "2026-10-05 093000",
                           "garbage")])
        s = summarize(recs)
        self.assertEqual(s["by_hour"], {})
        self.assertEqual(s["untimed_exits"], 4)
        self.assertEqual(s["net"], 20.0)

    def test_entries_do_not_create_hour_buckets(self):
        recs = [{"event": "entry", "time": "2026-10-05T09:45:00-04:00"}]
        s = summarize(recs)
        self.assertEqual(s["by_hour"], {})
        self.assertEqual(s["untimed_exits"], 0)


class TestBySide(unittest.TestCase):
    def test_empty_has_no_sides(self):
        s = summarize([])
        self.assertEqual(s["by_side"], {})

    def test_side_buckets_and_nets(self):
        recs = (exits([100, -40], side="CALL")
                + exits([-10, -10, 30], side="PUT"))
        s = summarize(recs)
        self.assertEqual(list(s["by_side"]), ["CALL", "PUT"])
        self.assertEqual(s["by_side"]["CALL"]["net"], 60.0)
        self.assertEqual(s["by_side"]["CALL"]["exits"], 2)
        self.assertEqual(s["by_side"]["PUT"]["net"], 10.0)
        self.assertEqual(s["by_side"]["PUT"]["expectancy"], 3.33)
        self.assertEqual(s["net"], 70.0)  # side nets sum to overall net

    def test_side_buckets_carry_path_stats(self):
        s = summarize(exits([100, -40, -20], side="PUT"))
        h = s["by_side"]["PUT"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_side_normalization(self):
        recs = (exits([10], side="call") + exits([20], side="C")
                + exits([30], side=" Put ") + exits([40], side="P"))
        s = summarize(recs)
        self.assertEqual(list(s["by_side"]), ["CALL", "PUT"])
        self.assertEqual(s["by_side"]["CALL"]["net"], 30.0)
        self.assertEqual(s["by_side"]["PUT"]["net"], 70.0)

    def test_missing_or_blank_side_is_unknown_bucket(self):
        recs = (exits([5]) + exits([15], side="")
                + exits([25], side="   "))
        s = summarize(recs)
        self.assertEqual(list(s["by_side"]), ["?"])
        self.assertEqual(s["by_side"]["?"]["net"], 45.0)
        self.assertEqual(s["net"], 45.0)

    def test_entries_do_not_create_side_buckets(self):
        recs = [{"event": "entry", "side": "CALL",
                 "time": "2026-10-05T09:45:00-04:00"}]
        s = summarize(recs)
        self.assertEqual(s["by_side"], {})


def sig_entry(signal, symbol="QQQ", occ=None, **kw):
    rec = {"event": "entry", "symbol": symbol, "reason": signal, **kw}
    if occ is not None:
        rec["occ"] = occ
    return rec


def sig_exit(pnl, symbol="QQQ", occ=None, **kw):
    rec = {"event": "exit", "symbol": symbol, "est_pnl": pnl, **kw}
    if occ is not None:
        rec["occ"] = occ
    return rec


class TestBySignal(unittest.TestCase):
    def test_empty_has_no_signals(self):
        s = summarize([])
        self.assertEqual(s["by_signal"], {})
        self.assertEqual(s["unsignaled_exits"], 0)

    def test_exits_bucket_under_their_entry_signal(self):
        recs = [sig_entry("vwap-cross-up"), sig_exit(100),
                sig_entry("orb-breakout-up"), sig_exit(-40),
                sig_entry("vwap-cross-up"), sig_exit(30)]
        s = summarize(recs)
        self.assertEqual(list(s["by_signal"]),
                         ["orb-breakout-up", "vwap-cross-up"])
        self.assertEqual(s["by_signal"]["vwap-cross-up"]["net"], 130.0)
        self.assertEqual(s["by_signal"]["vwap-cross-up"]["exits"], 2)
        self.assertEqual(s["by_signal"]["orb-breakout-up"]["net"], -40.0)
        self.assertEqual(s["unsignaled_exits"], 0)
        self.assertEqual(s["net"], 90.0)  # signal nets sum to overall net

    def test_pairing_is_per_symbol_when_interleaved(self):
        recs = [sig_entry("vwap-cross-up", symbol="QQQ"),
                sig_entry("ema50-cross-dn", symbol="SPY"),
                sig_exit(-10, symbol="SPY"),   # exits first, still SPY's
                sig_exit(50, symbol="QQQ")]
        s = summarize(recs)
        self.assertEqual(s["by_signal"]["ema50-cross-dn"]["net"], -10.0)
        self.assertEqual(s["by_signal"]["vwap-cross-up"]["net"], 50.0)

    def test_occ_match_beats_fifo(self):
        # Two open entries on one symbol (never live, but a hand-kept
        # ledger can hold them): the exit's OCC picks its own entry.
        recs = [sig_entry("vwap-cross-up", occ="QQQ260105C00500000"),
                sig_entry("orb-breakout-up", occ="QQQ260105C00510000"),
                sig_exit(70, occ="QQQ260105C00510000"),
                sig_exit(-20, occ="QQQ260105C00500000")]
        s = summarize(recs)
        self.assertEqual(s["by_signal"]["orb-breakout-up"]["net"], 70.0)
        self.assertEqual(s["by_signal"]["vwap-cross-up"]["net"], -20.0)

    def test_unsignaled_exit_counts_overall_but_not_by_signal(self):
        recs = [sig_exit(45)]  # no entry ahead of it (rotated ledger)
        s = summarize(recs)
        self.assertEqual(s["exits"], 1)
        self.assertEqual(s["net"], 45.0)
        self.assertEqual(s["by_signal"], {})
        self.assertEqual(s["unsignaled_exits"], 1)

    def test_exit_before_entry_does_not_steal_it(self):
        recs = [sig_exit(10),                      # unmatched: unsignaled
                sig_entry("vwap-cross-dn"), sig_exit(-30)]
        s = summarize(recs)
        self.assertEqual(s["unsignaled_exits"], 1)
        self.assertEqual(s["by_signal"]["vwap-cross-dn"]["net"], -30.0)
        self.assertEqual(s["net"], -20.0)

    def test_unpriced_exit_still_consumes_its_entry(self):
        recs = [sig_entry("ema50-cross-up"),
                {"event": "exit", "symbol": "QQQ"},  # unpriced exit
                sig_exit(25)]  # nothing left to pair with
        s = summarize(recs)
        self.assertEqual(s["unpriced_exits"], 1)
        self.assertEqual(s["unsignaled_exits"], 1)
        self.assertEqual(s["by_signal"], {})

    def test_missing_entry_reason_buckets_unknown(self):
        recs = [{"event": "entry", "symbol": "QQQ"}, sig_exit(15)]
        s = summarize(recs)
        self.assertEqual(list(s["by_signal"]), ["?"])
        self.assertEqual(s["by_signal"]["?"]["net"], 15.0)

    def test_signal_buckets_carry_path_stats_and_open_entry_ignored(self):
        recs = [sig_entry("vwap-cross-up"), sig_exit(100),
                sig_entry("vwap-cross-up"), sig_exit(-40),
                sig_entry("orb-breakdown-dn")]  # still open: no bucket
        s = summarize(recs)
        h = s["by_signal"]["vwap-cross-up"]
        self.assertEqual(h["max_drawdown"], 40.0)
        self.assertEqual(h["current_streak"], -1)
        self.assertNotIn("orb-breakdown-dn", s["by_signal"])


def hold_pair(pnl, entry_time, exit_time, symbol="QQQ", **kw):
    return [{"event": "entry", "symbol": symbol,
             "time": entry_time, "reason": "vwap-cross-up"},
            {"event": "exit", "symbol": symbol, "est_pnl": pnl,
             "time": exit_time, **kw}]


D = "2026-10-05T"


class TestByHold(unittest.TestCase):
    def test_empty_has_no_holds(self):
        s = summarize([])
        self.assertEqual(s["by_hold"], {})
        self.assertEqual(s["unheld_exits"], 0)
        self.assertEqual(s["hold"]["timed_exits"], 0)
        self.assertIsNone(s["hold"]["avg_hold_min"])
        self.assertIsNone(s["hold"]["median_hold_min"])

    def test_hold_buckets_in_session_order_and_nets(self):
        recs = (hold_pair(100, D + "09:35:00-04:00", D + "09:38:00-04:00")
                + hold_pair(-40, D + "10:00:00-04:00", D + "10:10:00-04:00")
                + hold_pair(30, D + "11:00:00-04:00", D + "12:30:00-04:00"))
        s = summarize(recs)
        self.assertEqual(list(s["by_hold"]), ["0-4m", "5-14m", "60m+"])
        self.assertEqual(s["by_hold"]["0-4m"]["net"], 100.0)
        self.assertEqual(s["by_hold"]["5-14m"]["net"], -40.0)
        self.assertEqual(s["by_hold"]["60m+"]["net"], 30.0)
        self.assertEqual(s["net"], 90.0)  # hold nets sum to overall net
        self.assertEqual(s["unheld_exits"], 0)

    def test_bucket_boundaries(self):
        # 4:59 -> 0-4m; exactly 5:00 -> 5-14m; 15:00 -> 15-29m;
        # 30:00 -> 30-59m; exactly 60:00 -> 60m+.
        recs = (hold_pair(1, D + "09:00:00-04:00", D + "09:04:59-04:00")
                + hold_pair(2, D + "09:10:00-04:00", D + "09:15:00-04:00")
                + hold_pair(3, D + "09:20:00-04:00", D + "09:35:00-04:00")
                + hold_pair(4, D + "09:40:00-04:00", D + "10:10:00-04:00")
                + hold_pair(5, D + "10:20:00-04:00", D + "11:20:00-04:00"))
        s = summarize(recs)
        self.assertEqual(list(s["by_hold"]),
                         ["0-4m", "5-14m", "15-29m", "30-59m", "60m+"])
        self.assertEqual([s["by_hold"][k]["net"] for k in s["by_hold"]],
                         [1.0, 2.0, 3.0, 4.0, 5.0])

    def test_hold_aggregates_mean_median_min_max(self):
        # Holds of 2, 10, 20, 40 minutes: mean 18, median (10+20)/2=15.
        recs = (hold_pair(10, D + "09:00:00-04:00", D + "09:02:00-04:00")
                + hold_pair(10, D + "09:10:00-04:00", D + "09:20:00-04:00")
                + hold_pair(10, D + "09:30:00-04:00", D + "09:50:00-04:00")
                + hold_pair(10, D + "10:00:00-04:00", D + "10:40:00-04:00"))
        h = summarize(recs)["hold"]
        self.assertEqual(h["timed_exits"], 4)
        self.assertEqual(h["avg_hold_min"], 18.0)
        self.assertEqual(h["median_hold_min"], 15.0)
        self.assertEqual(h["min_hold_min"], 2.0)
        self.assertEqual(h["max_hold_min"], 40.0)

    def test_unheld_exits_count_overall_but_not_by_hold(self):
        recs = (hold_pair(10, D + "09:00:00-04:00", D + "09:03:00-04:00")
                + [sig_exit(20)]  # no entry at all: unsignaled + unheld
                + hold_pair(30, "garbage", D + "09:30:00-04:00")
                + hold_pair(40, D + "10:00:00-04:00", "2026-10-05")
                + hold_pair(50, D + "11:00:00-04:00", D + "10:00:00-04:00"))
        s = summarize(recs)
        self.assertEqual(s["exits"], 5)
        self.assertEqual(s["net"], 150.0)
        self.assertEqual(s["unheld_exits"], 4)
        self.assertEqual(list(s["by_hold"]), ["0-4m"])
        self.assertEqual(s["hold"]["timed_exits"], 1)

    def test_unpriced_exit_consumes_entry_but_is_not_unheld(self):
        recs = ([{"event": "entry", "symbol": "QQQ",
                  "time": D + "09:00:00-04:00", "reason": "vwap-cross-up"},
                 {"event": "exit", "symbol": "QQQ",
                  "time": D + "09:05:00-04:00"}]  # unpriced exit
                + [sig_exit(25, time=D + "09:20:00-04:00")])
        s = summarize(recs)
        self.assertEqual(s["unpriced_exits"], 1)
        self.assertEqual(s["unheld_exits"], 1)  # only the unpaired priced one
        self.assertEqual(s["by_hold"], {})

    def test_hold_buckets_carry_path_stats(self):
        recs = (hold_pair(100, D + "09:00:00-04:00", D + "09:02:00-04:00")
                + hold_pair(-40, D + "09:10:00-04:00", D + "09:13:00-04:00")
                + hold_pair(-20, D + "09:20:00-04:00", D + "09:21:00-04:00"))
        h = summarize(recs)["by_hold"]["0-4m"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_hold_pairing_is_per_symbol(self):
        recs = (hold_pair(10, D + "09:00:00-04:00", D + "09:03:00-04:00",
                          symbol="QQQ")
                + hold_pair(-5, D + "09:00:00-04:00", D + "10:30:00-04:00",
                            symbol="SPY"))
        s = summarize(recs)
        self.assertEqual(s["by_hold"]["0-4m"]["net"], 10.0)
        self.assertEqual(s["by_hold"]["60m+"]["net"], -5.0)


class TestByWeekday(unittest.TestCase):
    # 2026-10-05 is a Monday; that week runs Mon 10-05 .. Sun 10-11.
    def test_empty_has_no_weekdays(self):
        s = summarize([])
        self.assertEqual(s["by_weekday"], {})

    def test_weekday_buckets_in_week_order_and_nets(self):
        # Inserted Friday first on purpose: buckets print Mon first.
        recs = (day_exits("2026-10-09", [30])            # Fri
                + day_exits("2026-10-05", [100, -40])    # Mon
                + day_exits("2026-10-07", [-10])         # Wed
                + day_exits("2026-10-12", [50]))         # next Mon pools
        s = summarize(recs)
        self.assertEqual(list(s["by_weekday"]), ["Mon", "Wed", "Fri"])
        self.assertEqual(s["by_weekday"]["Mon"]["net"], 110.0)
        self.assertEqual(s["by_weekday"]["Mon"]["exits"], 3)
        self.assertEqual(s["by_weekday"]["Wed"]["net"], -10.0)
        self.assertEqual(s["by_weekday"]["Fri"]["expectancy"], 30.0)
        self.assertEqual(s["net"], 130.0)  # weekday nets sum to overall

    def test_weekend_dates_still_bucket(self):
        recs = (day_exits("2026-10-10", [10])   # Sat
                + day_exits("2026-10-11", [20]))  # Sun
        s = summarize(recs)
        self.assertEqual(list(s["by_weekday"]), ["Sat", "Sun"])
        self.assertEqual(s["by_weekday"]["Sun"]["net"], 20.0)

    def test_weekday_buckets_carry_path_stats(self):
        s = summarize(day_exits("2026-10-06", [100, -40, -20]))  # Tue
        h = s["by_weekday"]["Tue"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_undated_exits_count_overall_but_not_by_weekday(self):
        recs = (day_exits("2026-10-05", [10])
                + exits([20])  # no time at all
                + [{"event": "exit", "est_pnl": 30, "time": "garbage"}])
        s = summarize(recs)
        self.assertEqual(s["exits"], 3)
        self.assertEqual(s["net"], 60.0)
        self.assertEqual(s["undated_exits"], 2)
        self.assertEqual(list(s["by_weekday"]), ["Mon"])
        self.assertEqual(s["by_weekday"]["Mon"]["net"], 10.0)

    def test_impossible_date_is_unweekdayed(self):
        # Digit-shaped (passes _day_key) but not a real calendar date.
        recs = [{"event": "exit", "est_pnl": 15,
                 "time": "2026-13-40T10:00:00-04:00"}]
        s = summarize(recs)
        self.assertEqual(s["exits"], 1)
        self.assertEqual(s["net"], 15.0)
        self.assertEqual(s["by_weekday"], {})

    def test_known_week_maps_each_day(self):
        week = [("2026-10-05", "Mon"), ("2026-10-06", "Tue"),
                ("2026-10-07", "Wed"), ("2026-10-08", "Thu"),
                ("2026-10-09", "Fri")]
        recs = []
        for i, (day, _label) in enumerate(week):
            recs += day_exits(day, [float(i + 1)])
        s = summarize(recs)
        self.assertEqual(list(s["by_weekday"]),
                         ["Mon", "Tue", "Wed", "Thu", "Fri"])
        for i, (_day, label) in enumerate(week):
            self.assertEqual(s["by_weekday"][label]["net"], float(i + 1))

    def test_entries_do_not_create_weekday_buckets(self):
        recs = [{"event": "entry", "time": "2026-10-05T09:45:00-04:00"}]
        s = summarize(recs)
        self.assertEqual(s["by_weekday"], {})


def entry_hour_pair(pnl, entry_time, exit_time, symbol="QQQ", **kw):
    return [{"event": "entry", "symbol": symbol,
             "time": entry_time, "reason": "vwap-cross-up"},
            {"event": "exit", "symbol": symbol, "est_pnl": pnl,
             "time": exit_time, **kw}]


class TestByEntryHour(unittest.TestCase):
    def test_empty_has_no_entry_hours(self):
        s = summarize([])
        self.assertEqual(s["by_entry_hour"], {})
        self.assertEqual(s["unentrytimed_exits"], 0)

    def test_entry_hour_buckets_use_entry_time_not_exit_time(self):
        # Entered 09, flattened 15: buckets under 09, not 15.
        recs = (entry_hour_pair(100, D + "09:35:00-04:00",
                                D + "15:45:00-04:00")
                + entry_hour_pair(-40, D + "09:50:00-04:00",
                                  D + "10:05:00-04:00")
                + entry_hour_pair(30, D + "14:10:00-04:00",
                                  D + "14:20:00-04:00"))
        s = summarize(recs)
        self.assertEqual(list(s["by_entry_hour"]), ["09", "14"])
        self.assertEqual(s["by_entry_hour"]["09"]["net"], 60.0)
        self.assertEqual(s["by_entry_hour"]["09"]["exits"], 2)
        self.assertEqual(s["by_entry_hour"]["14"]["expectancy"], 30.0)
        self.assertEqual(s["net"], 90.0)  # entry-hour nets sum to overall
        # The same exits bucket differently by (exit) hour.
        self.assertEqual(list(s["by_hour"]), ["10", "14", "15"])
        self.assertEqual(s["unentrytimed_exits"], 0)

    def test_entry_hour_buckets_sort_in_session_order(self):
        recs = (entry_hour_pair(30, D + "15:00:00-04:00",
                                D + "15:10:00-04:00")
                + entry_hour_pair(10, D + "09:00:00-04:00",
                                  D + "09:05:00-04:00"))
        s = summarize(recs)
        self.assertEqual(list(s["by_entry_hour"]), ["09", "15"])

    def test_entry_hour_buckets_carry_path_stats(self):
        recs = (entry_hour_pair(100, D + "10:00:00-04:00",
                                D + "10:05:00-04:00")
                + entry_hour_pair(-40, D + "10:20:00-04:00",
                                  D + "10:25:00-04:00")
                + entry_hour_pair(-20, D + "10:40:00-04:00",
                                  D + "10:45:00-04:00"))
        h = summarize(recs)["by_entry_hour"]["10"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_unentrytimed_exits_count_overall_but_not_by_entry_hour(self):
        recs = (entry_hour_pair(10, D + "09:00:00-04:00",
                                D + "09:03:00-04:00")
                + [sig_exit(20, time=D + "10:00:00-04:00")]  # no entry
                + entry_hour_pair(30, "garbage", D + "11:00:00-04:00")
                + entry_hour_pair(40, "2026-10-05", D + "12:00:00-04:00"))
        s = summarize(recs)
        self.assertEqual(s["exits"], 4)
        self.assertEqual(s["net"], 100.0)
        self.assertEqual(s["unentrytimed_exits"], 3)
        self.assertEqual(list(s["by_entry_hour"]), ["09"])
        self.assertEqual(s["by_entry_hour"]["09"]["net"], 10.0)

    def test_entrytimed_gap_is_distinct_from_untimed_and_unsignaled(self):
        # Entry exists with a usable time but the EXIT time is garbage:
        # untimed (exit) yet still entry-timed; signal still pairs.
        recs = entry_hour_pair(25, D + "09:00:00-04:00", "garbage")
        s = summarize(recs)
        self.assertEqual(s["untimed_exits"], 1)
        self.assertEqual(s["unentrytimed_exits"], 0)
        self.assertEqual(s["unsignaled_exits"], 0)
        self.assertEqual(s["by_entry_hour"]["09"]["net"], 25.0)

    def test_unpriced_exit_consumes_entry_but_is_not_unentrytimed(self):
        recs = ([{"event": "entry", "symbol": "QQQ",
                  "time": D + "09:00:00-04:00", "reason": "vwap-cross-up"},
                 {"event": "exit", "symbol": "QQQ",
                  "time": D + "09:05:00-04:00"}]  # unpriced exit
                + [sig_exit(25, time=D + "09:20:00-04:00")])
        s = summarize(recs)
        self.assertEqual(s["unpriced_exits"], 1)
        # Only the unpaired priced exit counts.
        self.assertEqual(s["unentrytimed_exits"], 1)
        self.assertEqual(s["by_entry_hour"], {})

    def test_entry_hour_pairing_is_per_symbol(self):
        recs = (entry_hour_pair(10, D + "09:00:00-04:00",
                                D + "09:03:00-04:00", symbol="QQQ")
                + entry_hour_pair(-5, D + "13:00:00-04:00",
                                  D + "13:30:00-04:00", symbol="SPY"))
        s = summarize(recs)
        self.assertEqual(s["by_entry_hour"]["09"]["net"], 10.0)
        self.assertEqual(s["by_entry_hour"]["13"]["net"], -5.0)


class TestBySymbolSignal(unittest.TestCase):
    def test_empty_has_no_cross_buckets(self):
        s = summarize([])
        self.assertEqual(s["by_symbol_signal"], {})

    def test_cross_buckets_split_symbol_and_signal(self):
        recs = [sig_entry("vwap-cross-up", symbol="QQQ"), sig_exit(100),
                sig_entry("orb-breakout-up", symbol="QQQ"),
                sig_exit(-40, symbol="QQQ"),
                sig_entry("vwap-cross-up", symbol="SPY"),
                sig_exit(30, symbol="SPY")]
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_signal"]),
                         ["QQQ / orb-breakout-up", "QQQ / vwap-cross-up",
                          "SPY / vwap-cross-up"])
        self.assertEqual(s["by_symbol_signal"]["QQQ / vwap-cross-up"]["net"],
                         100.0)
        self.assertEqual(
            s["by_symbol_signal"]["QQQ / orb-breakout-up"]["expectancy"],
            -40.0)
        self.assertEqual(s["by_symbol_signal"]["SPY / vwap-cross-up"]["net"],
                         30.0)
        self.assertEqual(s["net"], 90.0)  # cross nets sum to overall

    def test_cross_cut_unpools_what_both_parent_cuts_pool(self):
        # VWAP earns on QQQ and bleeds on IWM: pooled by_signal reads
        # +10 net, pooled by_symbol hides the trigger split entirely.
        recs = [sig_entry("vwap-cross-up", symbol="QQQ"),
                sig_exit(60, symbol="QQQ"),
                sig_entry("vwap-cross-up", symbol="IWM"),
                sig_exit(-50, symbol="IWM")]
        s = summarize(recs)
        self.assertEqual(s["by_signal"]["vwap-cross-up"]["net"], 10.0)
        self.assertEqual(s["by_symbol_signal"]["QQQ / vwap-cross-up"]["net"],
                         60.0)
        self.assertEqual(s["by_symbol_signal"]["IWM / vwap-cross-up"]["net"],
                         -50.0)

    def test_unsignaled_exit_counts_overall_but_not_cross(self):
        recs = [sig_exit(45, symbol="SPY")]  # no entry ahead of it
        s = summarize(recs)
        self.assertEqual(s["exits"], 1)
        self.assertEqual(s["net"], 45.0)
        self.assertEqual(s["by_symbol_signal"], {})
        self.assertEqual(s["unsignaled_exits"], 1)

    def test_missing_entry_reason_buckets_unknown_signal(self):
        recs = [{"event": "entry", "symbol": "SPY"}, sig_exit(15, symbol="SPY")]
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_signal"]), ["SPY / ?"])
        self.assertEqual(s["by_symbol_signal"]["SPY / ?"]["net"], 15.0)

    def test_cross_buckets_carry_path_stats(self):
        recs = [sig_entry("ema50-cross-dn", symbol="IWM"),
                sig_exit(100, symbol="IWM"),
                sig_entry("ema50-cross-dn", symbol="IWM"),
                sig_exit(-40, symbol="IWM"),
                sig_entry("ema50-cross-dn", symbol="IWM"),
                sig_exit(-20, symbol="IWM")]
        h = summarize(recs)["by_symbol_signal"]["IWM / ema50-cross-dn"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_occ_match_pairs_cross_bucket_per_contract(self):
        recs = [sig_entry("vwap-cross-up", symbol="QQQ",
                          occ="QQQ260105C00500000"),
                sig_entry("orb-breakout-up", symbol="QQQ",
                          occ="QQQ260105C00510000"),
                sig_exit(70, occ="QQQ260105C00510000"),
                sig_exit(-20, occ="QQQ260105C00500000")]
        s = summarize(recs)
        self.assertEqual(
            s["by_symbol_signal"]["QQQ / orb-breakout-up"]["net"], 70.0)
        self.assertEqual(
            s["by_symbol_signal"]["QQQ / vwap-cross-up"]["net"], -20.0)

    def test_unpriced_exit_consumes_entry_but_is_not_crossed(self):
        recs = [sig_entry("vwap-cross-up", symbol="QQQ"),
                {"event": "exit", "symbol": "QQQ"},  # unpriced exit
                sig_exit(25, symbol="QQQ")]  # nothing left to pair with
        s = summarize(recs)
        self.assertEqual(s["unpriced_exits"], 1)
        self.assertEqual(s["unsignaled_exits"], 1)
        self.assertEqual(s["by_symbol_signal"], {})

    def test_open_entry_alone_creates_no_cross_bucket(self):
        recs = [sig_entry("orb-breakdown-dn", symbol="SPY")]
        s = summarize(recs)
        self.assertEqual(s["by_symbol_signal"], {})


class TestBySymbolWeekday(unittest.TestCase):
    # 2026-10-05 is a Monday; that week runs Mon 10-05 .. Sun 10-11.
    def test_empty_has_no_cross_buckets(self):
        s = summarize([])
        self.assertEqual(s["by_symbol_weekday"], {})

    def test_cross_buckets_split_symbol_and_weekday_in_order(self):
        # Inserted out of order on purpose: buckets order by symbol,
        # then Mon-Sun within the symbol.
        recs = (day_exits("2026-10-09", [30], symbol="QQQ")      # Fri
                + day_exits("2026-10-05", [100, -40], symbol="QQQ")  # Mon
                + day_exits("2026-10-05", [-10], symbol="SPY")   # Mon
                + day_exits("2026-10-07", [20], symbol="IWM"))   # Wed
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_weekday"]),
                         ["IWM / Wed", "QQQ / Mon", "QQQ / Fri",
                          "SPY / Mon"])
        self.assertEqual(s["by_symbol_weekday"]["QQQ / Mon"]["net"], 60.0)
        self.assertEqual(s["by_symbol_weekday"]["QQQ / Mon"]["exits"], 2)
        self.assertEqual(s["by_symbol_weekday"]["QQQ / Fri"]["expectancy"],
                         30.0)
        self.assertEqual(s["by_symbol_weekday"]["SPY / Mon"]["net"], -10.0)
        self.assertEqual(s["net"], 100.0)  # cross nets sum to overall

    def test_cross_cut_unpools_what_both_parent_cuts_pool(self):
        # Monday earns on QQQ and bleeds on IWM: pooled by_weekday
        # reads +10 for Monday, pooled by_symbol hides the day split.
        recs = (day_exits("2026-10-05", [60], symbol="QQQ")
                + day_exits("2026-10-05", [-50], symbol="IWM"))
        s = summarize(recs)
        self.assertEqual(s["by_weekday"]["Mon"]["net"], 10.0)
        self.assertEqual(s["by_symbol_weekday"]["QQQ / Mon"]["net"], 60.0)
        self.assertEqual(s["by_symbol_weekday"]["IWM / Mon"]["net"], -50.0)

    def test_same_symbol_weekday_pools_across_weeks(self):
        recs = (day_exits("2026-10-05", [40], symbol="QQQ")   # Mon wk 1
                + day_exits("2026-10-12", [25], symbol="QQQ"))  # Mon wk 2
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_weekday"]), ["QQQ / Mon"])
        self.assertEqual(s["by_symbol_weekday"]["QQQ / Mon"]["net"], 65.0)
        self.assertEqual(s["by_symbol_weekday"]["QQQ / Mon"]["exits"], 2)

    def test_cross_buckets_carry_path_stats(self):
        recs = day_exits("2026-10-06", [100, -40, -20], symbol="IWM")  # Tue
        h = summarize(recs)["by_symbol_weekday"]["IWM / Tue"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_undated_exits_count_overall_but_not_cross(self):
        recs = (day_exits("2026-10-05", [10], symbol="QQQ")
                + exits([20], symbol="QQQ")  # no time at all
                + [{"event": "exit", "est_pnl": 30, "symbol": "QQQ",
                    "time": "garbage"}])
        s = summarize(recs)
        self.assertEqual(s["exits"], 3)
        self.assertEqual(s["net"], 60.0)
        self.assertEqual(s["undated_exits"], 2)
        self.assertEqual(list(s["by_symbol_weekday"]), ["QQQ / Mon"])
        self.assertEqual(s["by_symbol_weekday"]["QQQ / Mon"]["net"], 10.0)

    def test_impossible_date_is_uncrossed(self):
        recs = [{"event": "exit", "est_pnl": 15, "symbol": "SPY",
                 "time": "2026-13-40T10:00:00-04:00"}]
        s = summarize(recs)
        self.assertEqual(s["exits"], 1)
        self.assertEqual(s["net"], 15.0)
        self.assertEqual(s["by_symbol_weekday"], {})

    def test_entries_and_missing_symbol_bucket(self):
        # An entry alone creates no bucket; a priced exit with no
        # symbol buckets under "? / Mon", matching by_symbol's "?".
        recs = ([{"event": "entry", "symbol": "QQQ",
                  "time": "2026-10-05T09:45:00-04:00"}]
                + day_exits("2026-10-05", [15]))
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_weekday"]), ["? / Mon"])
        self.assertEqual(s["by_symbol_weekday"]["? / Mon"]["net"], 15.0)


class TestBySymbolSide(unittest.TestCase):
    def test_empty_has_no_cross_buckets(self):
        s = summarize([])
        self.assertEqual(s["by_symbol_side"], {})

    def test_cross_buckets_split_symbol_and_side_in_order(self):
        # Inserted out of order on purpose: buckets order by symbol,
        # then CALL, PUT, other sides, "?" last within the symbol.
        recs = (exits([30], symbol="QQQ", side="PUT")
                + exits([100, -40], symbol="QQQ", side="CALL")
                + exits([-10], symbol="SPY", side="CALL")
                + exits([20], symbol="IWM", side="PUT")
                + exits([5], symbol="QQQ"))  # no side -> "?"
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_side"]),
                         ["IWM / PUT", "QQQ / CALL", "QQQ / PUT",
                          "QQQ / ?", "SPY / CALL"])
        self.assertEqual(s["by_symbol_side"]["QQQ / CALL"]["net"], 60.0)
        self.assertEqual(s["by_symbol_side"]["QQQ / CALL"]["exits"], 2)
        self.assertEqual(s["by_symbol_side"]["QQQ / PUT"]["expectancy"],
                         30.0)
        self.assertEqual(s["by_symbol_side"]["SPY / CALL"]["net"], -10.0)
        self.assertEqual(s["net"], 105.0)  # cross nets sum to overall

    def test_cross_cut_unpools_what_both_parent_cuts_pool(self):
        # Calls earn on QQQ and bleed on IWM: pooled by_side reads
        # +10 for CALL, pooled by_symbol hides the direction split.
        recs = (exits([60], symbol="QQQ", side="CALL")
                + exits([-50], symbol="IWM", side="CALL")
                + exits([-20], symbol="QQQ", side="PUT"))
        s = summarize(recs)
        self.assertEqual(s["by_side"]["CALL"]["net"], 10.0)
        self.assertEqual(s["by_symbol"]["QQQ"]["net"], 40.0)
        self.assertEqual(s["by_symbol_side"]["QQQ / CALL"]["net"], 60.0)
        self.assertEqual(s["by_symbol_side"]["IWM / CALL"]["net"], -50.0)
        self.assertEqual(s["by_symbol_side"]["QQQ / PUT"]["net"], -20.0)

    def test_side_normalization_matches_by_side(self):
        recs = (exits([10], symbol="QQQ", side="call")
                + exits([20], symbol="QQQ", side="C")
                + exits([30], symbol="QQQ", side=" Put ")
                + exits([40], symbol="QQQ", side="P"))
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_side"]),
                         ["QQQ / CALL", "QQQ / PUT"])
        self.assertEqual(s["by_symbol_side"]["QQQ / CALL"]["net"], 30.0)
        self.assertEqual(s["by_symbol_side"]["QQQ / PUT"]["net"], 70.0)

    def test_cross_buckets_carry_path_stats(self):
        recs = exits([100, -40, -20], symbol="IWM", side="PUT")
        h = summarize(recs)["by_symbol_side"]["IWM / PUT"]
        self.assertEqual(h["max_drawdown"], 60.0)
        self.assertEqual(h["current_streak"], -2)

    def test_unsignaled_and_undated_exits_are_still_crossed(self):
        # The side lives on the exit alone, so an exit with no entry
        # and no time still lands in a cross bucket — unlike the
        # signal and weekday cross cuts, nothing is excluded.
        recs = (exits([10], symbol="QQQ", side="CALL")
                + [{"event": "exit", "est_pnl": 30, "symbol": "QQQ",
                    "side": "CALL", "time": "garbage"}])
        s = summarize(recs)
        self.assertEqual(s["unsignaled_exits"], 2)
        self.assertEqual(s["undated_exits"], 2)
        self.assertEqual(list(s["by_symbol_side"]), ["QQQ / CALL"])
        self.assertEqual(s["by_symbol_side"]["QQQ / CALL"]["net"], 40.0)
        self.assertEqual(s["by_symbol_side"]["QQQ / CALL"]["exits"], 2)

    def test_unpriced_exit_is_not_crossed(self):
        recs = (exits([10], symbol="QQQ", side="CALL")
                + [{"event": "exit", "symbol": "QQQ", "side": "PUT"}])
        s = summarize(recs)
        self.assertEqual(s["unpriced_exits"], 1)
        self.assertEqual(list(s["by_symbol_side"]), ["QQQ / CALL"])
        self.assertEqual(s["by_symbol_side"]["QQQ / CALL"]["net"], 10.0)

    def test_entries_and_missing_symbol_bucket(self):
        # An entry alone creates no bucket; a priced exit with no
        # symbol buckets under "? / CALL", matching by_symbol's "?".
        recs = ([{"event": "entry", "symbol": "QQQ", "side": "CALL",
                  "time": "2026-10-05T09:45:00-04:00"}]
                + exits([15], side="CALL"))
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_side"]), ["? / CALL"])
        self.assertEqual(s["by_symbol_side"]["? / CALL"]["net"], 15.0)

    def test_other_sides_sort_between_put_and_unknown(self):
        recs = (exits([1], symbol="QQQ")
                + exits([2], symbol="QQQ", side="STRADDLE")
                + exits([3], symbol="QQQ", side="PUT")
                + exits([4], symbol="QQQ", side="CALL"))
        s = summarize(recs)
        self.assertEqual(list(s["by_symbol_side"]),
                         ["QQQ / CALL", "QQQ / PUT", "QQQ / STRADDLE",
                          "QQQ / ?"])


if __name__ == "__main__":
    unittest.main()
