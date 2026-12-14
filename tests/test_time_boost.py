import math

import pytest

from server.main import TIME_BOOST_MAX, calculate_time_boost


def test_pages_at_the_10_second_minimum_get_no_boost():
  assert calculate_time_boost(10_000) == 0.0
  assert calculate_time_boost(0) == 0.0


def test_boost_grows_with_time_instead_of_hitting_the_cap():
  one_minute = calculate_time_boost(60_000)
  five_minutes = calculate_time_boost(5 * 60_000)
  ten_minutes = calculate_time_boost(10 * 60_000)
  twenty_minutes = calculate_time_boost(20 * 60_000)
  assert 0 < one_minute < five_minutes < ten_minutes < twenty_minutes


def test_twenty_minutes_or_more_gets_the_maximum():
  assert calculate_time_boost(20 * 60_000) == pytest.approx(TIME_BOOST_MAX)
  assert calculate_time_boost(30 * 60_000) == TIME_BOOST_MAX
  assert calculate_time_boost(10 * 3_600_000) == TIME_BOOST_MAX
  assert calculate_time_boost(19 * 60_000) < TIME_BOOST_MAX


def test_old_formula_gave_every_saved_page_the_same_boost():
  # Regression guard: log1p(ms) / 80 was already over 0.1 at 10 s.
  assert min(0.1, math.log1p(10_000) / 80) == 0.1
  assert calculate_time_boost(11_000) < calculate_time_boost(600_000)
