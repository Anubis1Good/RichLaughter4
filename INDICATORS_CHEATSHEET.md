# INDICATORS_CHEATSHEET — каталог индикаторов `for_strategies/`

Полный каталог функций `for_strategies/*.py` (скан AST, 28.11.2026).
Конвенции: `add_*(df, ...)` **мутируют df на месте** (добавляют колонки) и возвращают df —
входят в цепочки `df = add_a(add_b(df))`. `get_*` / `_`-префиксованные — возвращают значения
(списки/Series/числа), df не мутируют. Периоды передаются именованными параметрами.

**Легенда каузальности** (статический анализ + ручная проверка):

| Маркер | Значение |
|---|---|
| ✅ | каузальна: только `.rolling`-окна / векторные window-расчёты / сдвиги в прошлое `shift(+k)`; значение на баре i зависит только от баров 0..i |
| 🔶 | формально каузальна, но рекурсивная (`ewm`, `cumsum`, цикл с переносом состояния): значение зависит от точки старта расчёта → между `check_strategy_faster` (полный df) и `check_strategy_window` (окно) возможен float-шум (PROJECT_CONTEXT §11.1 п.9); в новых стратегиях избегать |
| ⚠️ | НЕ каузальна: `shift(-k)`, `bfill`, симметричные окна, групповые/глобальные агрегаты — заглядывание в будущее (боевой контур такие данные не получит) |
| ♻️ | repaint по дизайну: зигзаг-семейство — последнее колено перерисовывается при появлении новых баров |
| 🔁 | динамические имена колонок (зависят от параметров) |

---

## `classic_indicators.py` (32 add_*)

| Функция | Колонки | Описание |
|---|---|---|
| `add_donchan_channel(df, period=20)` | `max_hb, min_hb, avarege` | ✅ Канал Дончиана: max(high)/min(low)/средняя за период |
| `add_sma(df, period=20, kind='close')` | `sma` | ✅ Простая скользящая средняя |
| `add_bollinger(df, period=20, kind='close', multiplier=2)` | `sma, bbu, bbd` | ✅ Полосы Боллинджера (SMA ± mult·std) |
| `add_fractals(df, period=5)` | `fractal_up, fractal_down` | ⚠️ Фракталы Билла Вильямса — симметричное окно `shift(±(period-1)/2)`, смотрит вперёд |
| `add_rsi(df, period=14, kind='close')` | `rsi` | ✅ RSI по скользящим средним прироста/падения |
| `add_rsi_tw(df, period=14, kind='close')` | `rsi_tw` | 🔶 RSI-TW («Слегка Mcfly») — ewm-сглаживание |
| `add_ema(df, period=20, kind='close')` | `ema` | 🔶 EMA — ewm |
| `add_stochastic(df, k_period=14, d_period=3, kind='close')` | `lowest_so, highest_so, %k, %d` | ✅ Стохастик %K/%D (окно + SMA) |
| `add_atr(df, period=5, kind='close')` | `high_low, high_close, low_close, tr, atr` | ✅ ATR (SMA от True Range) |
| `add_macd(data, short_window=12, long_window=26, signal_window=9)` | `ema_1, ema_2, macd, signal_line` | 🔶 MACD — ewm |
| `add_adx(df, adx_period=14)` | `tr, plus_dm, minus_dm, tr_smooth, plus_dm_smooth, minus_dm_smooth, plus_di, minus_di, dx, adx` | ✅ ADX/+DI/−DI (SMA-сглаживание) |
| `add_kama(df, period=30, fast_ema=2, slow_ema=30)` | `kama` | 🔶 KAMA (Kaufman Adaptive MA) — рекурсивный цикл с состоянием |
| `add_chop(df, chop_period=14)` | `tr, tr_sum, high_max, low_min, chop` | ✅ Choppiness Index (окна, логарифм) |
| `add_cci(df, period=20, kind='close')` | `cci` | ✅ Commodity Channel Index |
| `add_williams_r(df, period=14, kind='close')` | `williams_r` | ✅ Williams %R |
| `add_mfi(df, period=14)` | `mfi` | ✅ Money Flow Index (объёмный) |
| `add_awesome_oscillator(df, short_period=5, long_period=34)` | `ao` | ✅ Awesome Oscillator (SMA median-цены 5−34) |
| `add_roc(df, period=12, kind='close')` | `roc` | ✅ Rate of Change |
| `add_ultimate_oscillator(df, short_period=7, medium_period=14, long_period=28)` | `ultimate_oscillator` | ✅ Ultimate Oscillator (3 периода) |
| `add_cmo(df, period=14, kind='close')` | `cmo` | ✅ Chande Momentum Oscillator |
| `add_keltner_channel(df, period=20, multiplier=2)` | `keltner_middle, keltner_upper, keltner_lower` | 🔶 Канал Кельтнера — ewm-ATR |
| `add_ma_envelope(df, period=20, deviation=0.05)` | `sma, envelope_upper, envelope_lower` | ✅ MA-envelope (SMA ± deviation) |
| `add_std_dev_channel(df, period=20, multiplier=2)` | `sma, std_upper, std_lower` | ✅ Std-канал (SMA ± mult·std) |
| `add_linear_regression_channel(df, period=20, multiplier=2)` | `regression_middle, regression_upper, regression_lower` | ✅ LR-канал (rolling-регрессия, медленный) |
| `add_lrchl(df, period=20)` | `regression_upper, regression_lower` | ✅ LR-канал без средней (rolling, медленный) |
| `add_atr_channel(df, period=20, multiplier=2)` | `atr_upper, atr_lower` | ✅ ATR-канал (SMA ± mult·ATR) |
| `add_parabolic_sar(df, acceleration=0.02, maximum=0.2)` | `parabolic_sar` | 🔶 Parabolic SAR — рекурсивный цикл с состоянием |
| `add_volume_profile(df, period=14)` | `poc, value_area_high, value_area_low` | ✅ Volume Profile по окну (poc / границы value area; медленный цикл) |
| `add_rvi(df, period=14)` | `rvi` | 🔶 Relative Vigor Index — ewm |
| `add_pivot_points_by_bars(df, bars=5)` | `PP, R1, S1, R2, S2` | ⚠️ Pivot-уровни группы из `bars` баров, растянутые на всю группу — считаются по последнему бару группы |
| `add_chaikin_volatility(df, ema_period=10, change_period=10)` | `range, ema_range, chaikin_volatility` | 🔶 Chaikin Volatility — ewm |
| `add_supertrend(df, period=10, multiplier=3.0)` | `upper_band, lower_band, supertrend, in_uptrend` | 🔶 Supertrend — рекурсивный цикл; требует колонку `atr` |

## `classic_indicators2.py` (7 add_*) — regime-метрики, все ✅ векторные

| Функция | Колонки | Описание |
|---|---|---|
| `add_fractal_dimension_index(df, period=60, price_col='close')` | `fdi` | ✅ Fractal Dimension Index (Хигучи, упрощённый): «шероховатость» движения |
| `add_hurst_exponent(df, period=60, price_col='close')` | `hurst` | ✅ Показатель Хёрста (векторизованный R/S-анализ): персистентность/антиперсистентность |
| `add_vhf(df, period=28, price_col='close')` | `vhf` | ✅ Vertical Horizontal Filter (Адам Уайт): тренд/боковик |
| `add_variance_ratio(df, period=60, q=4, price_col='close')` | `vr, vr_z` | ✅ Variance Ratio + z-статистика Lo-MacKinlay Z2 |
| `add_range_compression_zscore(df, period=60, price_col='close')` | `rc_z` | ✅ Range Compression Z-Score: сжатие диапазона окна против истории |
| `add_percentile_rank(df, period=60, col='close', out_col='pct_rank')` | 🔁 `pct_rank` (имя из `out_col`) | ✅ Процентильный ранг текущего значения в окне |
| `add_composite_blender_score(df)` | `blender_score` | ✅ Композитный скор из уже рассчитанных индикаторов (не добавляет окон сам) |

## `pva_indicators.py` (36 add_* / get_*)

| Функция | Колонки | Описание |
|---|---|---|
| `add_vodka_channel(df, period=20)` | `top_mean, bottom_mean, avarege_mean` | ✅ Канал vodka (скользящие средние экстремумов) |
| `add_kusuruken_channel(df, period=20, period2=40)` | `max_hb, max_hb2, min_hb, min_hb2, avarege, avarege2` | ✅ Двойной канал Дончиана (два периода) |
| `add_kusuruken_bb(df, period_big=40, period_small=20, mult_big=3, mult_small=1.5)` | `sma_big, bbu_big, bbd_big, sma_small, bbu_small, bbd_small` | ✅ Двойные полосы Боллинджера (большая/малая) |
| `add_average_fractals_window(df, period=30, period_fractal=5, n_fractals=5)` | `ave_up, ave_down` (+temp `fractal_up/k`) | ✅ Средняя по последним n_fractals фрактальных окон (векторная) |
| `add_average_fractals(df, period=30, period_fractal=5)` | `ave_up, ave_down` | ✅ Средняя цена фракталов за окно |
| `add_extremes_fractals(df, period=5)` | `ext_up, ext_down` | ✅ Экстремумы фрактальных точек |
| `add_velcro_indicator(df, period_check=10)` | `delta_h, delta_l, lis, his, sis, velcro` | ✅ Velcro-индикатор (сравнение границ за period_check) |
| `add_kvas_channel(df, period=20)` | `delta_p, top_kvas, low_kvas` | ✅ Канал kvas |
| `add_kefir_channel(df, period=20)` | `delta_p, delta_t, delta_l, top_kefir, low_kefir` | ✅ Канал kefir |
| `add_hl_stair_fast(df, n=3, period=20)` | `stair` (+temp `last_dir/high/low`) | ✅ Ступени по high/low (цикл с состоянием из прошлого) |
| `add_pc_stair_fast(df, n=3, period=20)` | `stair` | ✅ Ступени по percent-каналу |
| `add_integrity_index(df, period=14)` | `spred, integrity, ii` | ✅ Integrity Index: целостность движения за окно |
| `add_cascade_channel(df, n=3, period=20, period_smooth=100)` | `stair, top_line, bottom_line` | ✅ Канал cascade (ступени + сглаженные границы) |
| `add_static_channel(df, period=60)` | `center_line, top_line, bottom_line` | ✅ Static channel (раз в period фиксирует границы) |
| `add_assessment_motion_index(df, period=100, period_filter=50)` | `ami, ami_filter` | ✅ Assessment Motion Index + его SMA-фильтр |
| `add_hope_channel(df, n=3, period=100, shift=10)` | `stair, top_line, bottom_line` | ✅ Канал hope (ступени со сдвигом) |
| `add_delta_fractals(df, period=1, period_fractals=5)` | `h_up, delta_up, cum_temp_up, fd_up, l_down, delta_down, cum_temp_down, fd_down` | ✅ Дельты фракталов (верх/низ), оптимизированная версия |
| `add_std_fractals_channel(df, period=5, period_sma=10)` | `sma, std_up, std_down` | ✅ Std-канал по фрактальным точкам |
| `add_mean_on_fractals(df, max_period=55, kind='rsi', period_fractal=5)` | `top_mean, bottom_mean` | ✅ Средний индикатор (rsi/sma) в фрактальных точках |
| `add_diffmean_fractals_channel(df, period=2, kind='sma')` | `dmu, dmd` | ✅ Разности средних фрактальных границ |
| `add_sdiffmean_fractals_channel(df, period=2, kind='sma', period_smooth=20)` | `sdmu, sdmd` | ✅ Сглаженные разности средних фрактальных границ |
| `add_ext_on_fractals(df, max_period=55, kind='rsi', period_fractal=5)` | `top_ext, bottom_ext` | ✅ Экстремумы индикатора в фрактальных точках |
| `add_smooth_channel(df, period=20, smooth_features=('max_hb','min_hb','avarege'), variant_smooth='mean')` | (перезаписывает `smooth_features`) | ✅ Сглаживает указанные СУЩЕСТВУЮЩИЕ колонки rolling-агрегатом |
| `add_plus_delta_fc(df, period=1, period_fractal=5)` | `pdf_up, pdf_down` (+temp `delta_high/up_points`...) | ✅ Плюс-дельты фрактальных точек (серии up/down) |
| `add_exp_pdfc(df, period=1, period_fractal=5)` | `pdf_up, pdf_down` | 🔶 как add_plus_delta_fc, но с ewm-сглаживанием |
| `add_plus_delta_fc_window(df, period=55, period_fractal=5, n_fractals=5)` | `pdf_up, pdf_down` | ✅ Оконная версия pdf (по последним n_fractals) |
| `add_exp_pdfc_window(df, period=55, period_fractal=5, n_fractals=5)` | `pdf_up, pdf_down` | ✅ Оконная версия exp-pdfc |
| `add_stable_ma_direction(df, period=10, kind='sma')` | `diff_ma, dir_ma` | ✅ Стабильное направление MA (diff двух скользящих) |
| `add_quantile_params(df, period=10, kind='rsi', quantile=0.1)` | `top_q, bottom_q` | ✅ Квантили индикатора в окне (oversold/overbought-границы) |
| `add_ext_params(df, period=10, kind='rsi')` | `top_ext, bottom_ext` | ✅ Экстремальные зоны индикатора |
| `add_bbi(df, period=20, kind='close', multiplier=2)` | `sma, bbu, bbd, buff_bb, top_bb, bottom_bb, mult_bb, bbi` | ✅ BBI — индекс перепроданности по типу RSI на базе BB |
| `add_benefit(df, all_starts, all_ends, id, period=60)` | 🔁 (рабочие `long_changes`/`short_changes`) | ✅ Оценка выгоды входов (нужны списки входов/выходов; без промежуточных колонок) |
| `get_all_enter_exit_DC(df, kind_top, kind_bottom, window=100)` | — (возвращает списки) | ✅ Точки входа/выхода по каналу Дончиана за окно |
| `get_all_enter_exit_DC_(df, kind_top, kind_bottom)` | — (возвращает списки) | ✅ То же без ограничения окна |
| `get_all_lup(df, kind_top, kind_bottom)` | — (возвращает список) | ✅ LUP-точки по каналу |
| `add_simple_dynamics_ma(df, period=20, kind='sma', divider_period=1, epsilon=1e-10)` | `sdm` | ✅ Простая динамика MA (нормированное изменение) |

## `pva2_indicators.py` (12 add_*)

| Функция | Колонки | Описание |
|---|---|---|
| `add_perdirlong(df, period=20, use_s=True, use_v=True)` | `spred, dirlong, totalsum, dirlongsum, pedal, spred_vol, dirlong_vol, totalsum_vol, dirlongsum_vol, wpedal, diff_pedals` | ✅ Долгосрочное направление + «педали» (спред/объём) |
| `add_real_perdirlong(df, period=20, use_s=True, use_v=True)` | `spred, real_dir, dirlong, totalsum, dirlongsum, real_pedal, ..., real_wpedal, real_diff_pedals` | ✅ То же с реальным направлением (`real_*`) |
| `add_perchan_sma(df, period=50, percent=0.5)` | `mline_pcs, uline_pcs, dline_pcs` | ✅ Канал Перчана на SMA ± percent |
| `add_perchan_mid(df, percent=0.5)` | `mline_pcm, uline_pcm, dline_pcm` | ✅ Канал Перчана от средней бара |
| `add_two_perchan(df, fast_period=5, slow_period=50, fast_percent=0.5, slow_percent=1)` | `mline_fast, uline_fast, dline_fast, mline_slow, uline_slow, dline_slow` | ✅ Двойной канал Перчана (fast/slow) |
| `add_zebra(df, period=50, percent=0.5, n_zebra=3)` | 🔁 `mzebra, uzebra1..N, dzebra1..N` | ✅ «Зебра» — несколько перчан-каналов |
| `add_zechan(df, *periods)` | 🔁 `tdc0..N, ddc0..N, mdc0..N` | ✅ Дончиан-каналы по списку периодов (top/bottom/mid) |
| `add_velcro_bb(df, period_check=10)` | `dbb_h, dbb_l, lis_bb, his_bb, sis_bb, velcro_bb` | ✅ Velcro на полосах Боллинджера |
| `add_ratio_2ext_281026(df, period=70)` | `l_max, l_min, r_max, r_min, idx_l_max, idx_l_min, idx_r_max, idx_r_min` | ✅ Векторная версия: max/min в левой и правой половинах окна (+их индексы) |
| `add_ratio_2ext_roll_281026(df, period=70)` | `r_max, r_min, l_max, l_min` | ✅ Rolling-версия ratio_2ext |
| `add_per_above_sma(df, period_pts=10, period_sma=30, kind='close')` | `sma_fpt, pas` | ✅ Доля точек выше SMA за окно |
| `add_diff_ext_channel(df, period_dc=30, period_diff=10, type_roll_diff='mean')` | `top_dec, bot_dec, mean_dec` | ✅ Разности экстремумов Дончиана (окно + rolling-diff) |

## `zigzag_indicators.py` (37 add_*/get_* + 26 приватных хелперов)

> ⚠️ Группа в целом: классические зигзаги **репейнтят** последнее колено (♻️) — по дизайну
> точка подтверждается только будущим движением. Каузальные/оконные версии помечены отдельно.
> Для оконного теста использовать `add_zigzag_window_260926` (window-invariant).

| Функция | Колонки | Описание |
|---|---|---|
| `add_precent_zigzag(df, source='high_low', reversal=0.1, use_pct=True)` | `zigzag, zigzag_direction` | ♻️ Классический percent-зигзаг (линия/направление) |
| `add_dynamic_zigzag(df, source='high_low', n_std=1.5, method='std', period=20)` | `zigzag, zigzag_direction, reversal_threshold` | ⚠️♻️ Зигзаг с динамическим reversal по волатильности (bfill) |
| `add_dzz_peaks(df, source='high_low', n_std=1.5, method='std', period=20, drop_last=True)` | `zigzag, zigzag_peaks, zigzag_direction, reversal_threshold` | ⚠️♻️ Пики динамического зигзага (bfill); `drop_last` удаляет незавершённый пик |
| `add_zigzag180826(df, n_std=1.5, period=20)` | `zigzag, zigzag_direction, zigzag_peaks, reversal_threshold` | ⚠️♻️ Зигзаг (shift(-k)+bfill) |
| `add_percent_zz190826(df, source='high_low', percent_threshold=0.1, drop_last=False)` | `zigzag, zigzag_peaks, zigzag_direction, reversal_threshold` | ⚠️♻️ Percent-зигзаг (shift(-k)); недетерминирован между fast/window |
| `add_percent_zz_peaks(df, source='high_low', percent_threshold=0.1, drop_last=True)` | `zigzag, zigzag_peaks, zigzag_direction, reversal_threshold` | ♻️ Пики percent-зигзага |
| `add_dzz_level_channel(df)` | `upper_channel, lower_channel` | ✅ Канал уровней по готовым пикам зигзага (требует `zigzag_peaks`) |
| `add_dzz_line_channel(df, source='high_low', n_std=1.5, method='std', period=20)` | `zigzag, zigzag_peaks, ..., upper_channel, lower_channel` | ⚠️♻️ Зигзаг + линия канала (bfill) |
| `add_analys_dzz(df, period_sma=3)` | `trend, trend_sma` | ✅ Анализ направления готового зигзага (+SMA) |
| `add_analys_dzz180826(df, period_sma=3)` | `trend, trend_sma` | ✅ Старая версия анализа зигзага |
| `add_my_pattern_dzz(df, threshold=0.2)` | 🔁 `zp1..zp4, p1_2..p3_4, r12_23, r23_34, pattern, pattern18` | ♻️ Паттерн-18 по пикам зигзага (через пики) |
| `add_pattern18_dzz(df, threshold=0.2, buffer_percent=0.1)` | `pattern18, prev_pattern18` | ♻️ Pattern18 по dzz-пикам (+предыдущий паттерн) |
| `add_pattern18_dzz_shifted(df, threshold=0.2, buffer_percent=0.1)` | `pattern18, prev_pattern18` | ♻️ Версия с shift всех значений на 1 пик назад |
| `add_pattern18_dzz_czd(df, threshold=0.2, buffer_percent=0.1)` | `pattern18, prev_pattern18` | ♻️ Модифицированная версия pattern18 (czd) — используется VTE |
| `add_stop_loss_p18czd(df, divider=2)` | `cur_range, min_zp, max_zp, lsl, ssl` | ♻️ Стоп-лоссы (short/long) по последним пикам зигзага |
| `add_buffer_dzz(df, period=20)` | `hdz, ldz, hbzz, lbzz` | ♻️ Буферы вокруг зигзаг-пиков |
| `add_mean_dzz_peaks(df, period=2, buffer=0.1)` | `top_mean, bottom_mean, delta_mean, buffer_mean` | ♻️ Средние по последним пикам |
| `add_mean_peaks_wzz260926(df, buffer=0.1)` | `top_mean, bottom_mean, delta_mean, buffer_mean` | ✅ Средние по оконным пикам wzz |
| `add_plusdelta_dzz_peaks(df, period=2, buffer=0.1)` | `top_pd, bottom_pd, delta_pd, buffer_mean` | ♻️ Плюс-дельты dzz-пиков |
| `add_exp_plusdelta_dzz_peaks(df, period=2, buffer=0.1)` | `top_pd, bottom_pd, delta_pd, buffer_mean` | ⚠️♻️ То же с ewm |
| `add_plusdelta_peaks_wzz260926(df, buffer=0.1)` | `top_pd, bottom_pd, delta_pd, buffer_pd` | ✅ Плюс-дельты оконных пиков |
| `add_exp_plusdelta_peaks_wzz260926(df, buffer=0.1)` | `top_pd, bottom_pd, delta_pd, buffer_pd` | ✅ Оконная версия exp-плюс-дельт |
| `add_van_zigzag(df, period=7)` | `swing_high, swing_low, zigzag, zigzag_high, zigzag_low, zigzag_line` | ⚠️♻️ «Ван»-зигзаг (колонки swing_* коллизионны со старыми — учтено zai_smc) |
| `add_shift_zz_peaks(df, shift=1, add_lust_fake_peak=True)` | `zp_s, zp_istop` | ♻️ Сдвиг пиков зигзага назад |
| `get_rolling_extremes_indices(series, period, extremum)` | — (возвращает Series индексов) | ✅ Индексы экстремумов скользящих окон |
| `add_window_zigzag190826(df, period=55)` | 🔁 `wzp1..4, idx_wzp1..4, dir_wzp1..3, max_value, min_value, max_idx, min_idx` | ✅ Оконный зигзаг (старая версия) |
| `add_zigzag_window_210926(df, period=55, tol_frac=0.1)` | 🔁 `wzp1..N, idx_wzp1..N` | ✅ Оконный зигзаг (промежуточная версия) |
| `add_pattern18_zzw_210926(df, threshold=0.2, add_codes=False)` | `pattern18, pattern18_code` | ✅ Pattern18 по wzp1..4 |
| `add_zzw_levels(df, buffer_percent=0.1)` | `bzp1..4, target, btarget, mzp` | ✅ Уровни/цели по wzp1..4 (буфер buffer_percent) |
| `add_stop_loss_p18zzw(df, divider=2)` | `cur_range, lsl, ssl` | ✅ Стопы по wzp3/wzp4 |
| `add_pattern18_zzw_260926(df, threshold=0.2, add_codes=False)` | `pattern18, pattern18_code` | ✅ Pattern18 по 4 последним wzp (актуальная версия) |
| `add_zzw_levels_260926(df, buffer_percent=0.1)` | `zp1..4, bzp1..4, target, btarget, mzp` | ✅ Уровни/цели по 4 последним wzp (актуальная) |
| `add_stop_loss_p18zzw_260926(df, divider=2)` | `cur_range, lsl, ssl` | ✅ Стопы по 2 последним точкам зигзага (актуальная) |
| `add_drop_last_wzp(df, also_idx=True, also_derived=False)` | (удаляет колонки) | ✅ Удаляет последнюю `wzpN` (незавершённый пик) и опц. `idx_wzpN`/производные |
| `add_zigzag_window_260926(df, period=55, tol_frac=0.1, n_points=6)` | 🔁 `wzp1..n_points, idx_wzp1..n_points` | ✅ Оконный зигзаг (актуальная, window-invariant); `wzp{n}` — последний незавершённый |
| `add_mean_ind_wzz_peaks(df, kind='rsi')` | 🔁 `mean_H_<kind>, mean_L_<kind>` | ✅ Среднее индикатора в точках-максимумах/минимумах wzp |
| `add_extreme_ind_wzz_peaks(df, kind='rsi', window_mode='between', half_window=3)` | 🔁 `max_H_<kind>, min_L_<kind>` | ✅ Экстремум индикатора между точками wzp |

## `vsa_indicators.py` (17 add_* + 5 get_*)

| Функция | Колонки | Описание |
|---|---|---|
| `add_CDV(df)` | `delta, cdv` | 🔶 Cumulative Delta Volume — cumsum (значение зависит от начала df) |
| `add_real_vsa_stop_action(df, volume_threshold=1.2, trend_lookback=3)` | `avg_volume, volume_spike, downtrend, uptrend, real_stop_action` | ✅ Точные сигналы VSA Stop-Action |
| `add_vsa_stop_action(df, volume_multiplier=2.0, min_spread_ratio=0.7)` | `avg_volume, avg_spread, vsa_sa` | ✅ Stop-Action по VSA |
| `add_simple_stop_action(df, volume_multiplier=2.0, spread_multiplier=1.5, trend_lookback=3)` | `avg_volume, avg_spread, trend, sa_signal` | ✅ Упрощённый stop-action |
| `add_aggressive_stop_action(df, volume_multiplier=2.0, spread_multiplier=2.0, trend_lookback=2, min_volume=1000)` | `avg_volume, avg_spread, trend, sa_signal` | ✅ Агрессивный stop-action |
| `add_balanced_stop_action(df, volume_multiplier=1.5, spread_multiplier=1.2, trend_lookback=2, min_volume=1000)` | `avg_volume, avg_spread, trend, sa_signal` | ✅ Сбалансированный stop-action |
| `add_detect_volume_zones(df, window=10, volume_multiplier=1.5, spread_threshold=1.2)` | `mean_volume, volume_std, spread, mean_spread, spread_std, big_spred, big_bar, top_zone, bottom_zone, zone_width, mid_zone` | ✅ Зоны больших баров по объёму/спреду |
| `add_vsai(df, period=20)` | `hl, vsai, vsaima` | ✅ VSA-индикатор + SMA |
| `add_dvsai(df, period=20, mult=2)` | `hl, dvsai, dvsaima, dvsaiu, dvsaid` | ✅ Дельта-VSA + границы (up/down) |
| `add_cdvsai(df, period=20, period_ma1=10, period_ma2=5)` | `hl, dvsai, cum_dvsai, ma_cdv1, ma_cdv2` | 🔶 Накопленная дельта VSA + MA (окна) |
| `add_stop_price(df)` | `stop_long, stop_short` | ✅ Стоп-цены (real/vsa/simple/aggressive/balanced выбираются по контексту) |
| `add_rails(df)` | `rails, stop_long, stop_short` | ✅ Rails-паттерн + стопы |
| `add_allowance_rails(df)` | `sc, allowance` | ✅ Allowance-рельсы |
| `add_spred(df)` | `spred` | ✅ Спред бара (high−low) |
| `add_OGTA2_rails_info(df)` | `info` | ✅ Инфо-словарь rails для OGTA2 |
| `add_reversal_patterns(df)` | `rev_pat, c_o, l_o, l_c, h_o, h_c` | ✅ Реверс-паттерны VSA |
| `add_rails_slice(df)` | — (возвращает срез df) | служебная: срез после первого rails (row-wise) |
| `get_rails(row, df)` / `get_cancel_rails(row, df)` / `get_stop_price(row)` / `get_period_slice(row)` / `get_ogta2_info(row, df)` | — | get_*-хелперы по строке, df не мутируют |

## `ml_indicators.py` (3 add_*)

| Функция | Колонки | Описание |
|---|---|---|
| `add_segmented_regression_from_end(df, divider=60, std_dev=1.0, min_points=5)` | `regression_line, upper_channel, lower_channel, regression_slope, norm_slope` | ✅ Сегментная LR-регрессия «от конца окна» → канал ± std_dev |
| `add_find_similar_pattern_lite(df, window=20, lookback=1000, metric='correlation', forecast_length=30)` | `per_fs, forecast_high, forecast_low` | ✅ Похожий паттерн в ПРОШЛОЙ истории → прогноз high/low на forecast_length баров |
| `add_linear_regression_window(df, window=50, buffer_mode='std', buffer_mult=1.0, price_col='close')` | `lr_value, lr_slope, lr_slope_pct, lr_intercept, lr_buffer, lr_upper, lr_lower` | ✅ Векторизованный rolling-LR канал (cumsum, без цикла) |

## `arb_indicators.py` (1 get_*)

| Функция | Возвращает | Описание |
|---|---|---|
| `get_percent_diff_window(df, df2, window, smooth=None, kind='close')` | Series (`disc`) | ✅ % расхождение двух инструментов (каждый против своего `shift(window)`); опц. SMA-сглаживание; работает с копиями, df не мутирует; требует синхронных df |

## `zai_classic_indicators.py` — все ✅ каузальны (rolling/sliding_window_view)

| Функция | Колонки | Описание |
|---|---|---|
| `add_ichimoku(df, tenkan_period=9, kijun_period=26, senkou_b_period=52, displacement=26)` | `ichi_tenkan, ichi_kijun, ichi_senkou_a, ichi_senkou_b, ichi_cloud_top, ichi_cloud_bottom` | ✅ Ишимоку без Chikou: senkou построены по прошлым барам и сдвинуты вперёд shift(+displacement) |
| `add_aroon(df, period=25)` | `aroon_up, aroon_down, aroon_diff` | ✅ Aroon: «свежесть» максимума/минимума окна (векторный argmax) |
| `add_donchian_width(df, period=20, squeeze_period=100, squeeze_q=0.25)` | `dcw_width, dcw_squeeze` | ✅ Ширина Дончиана в % цены + флаг сжатия (квантиль ПРЕДЫДУЩИХ баров) |
| `add_elder_ray(df, period=13)` | `elder_bull, elder_bear, elder_dir` | ✅ Elder Ray на SMA (bull/bear power + направление) |
| `add_vortex(df, period=14)` | `vtx_plus, vtx_minus, vtx_diff` | ✅ Vortex: VI± = Σ(\|h−l_prev\|,\|l−h_prev\|)/ΣTR (TR по close.shift(1)) |
| `add_chaikin_money_flow(df, period=20)` | `cmf_value` | ✅ CMF: взвешенный по объёму MFM за окно |

## `zai_ml_indicators.py` — все ✅ (sliding_window_view, без рекурсии)

| Функция | Колонки | Описание |
|---|---|---|
| `add_return_autocorr(df, period=50, lag=1)` | `rac_corr` | ✅ Автокорреляция доходностей (лаг lag за окно): тренд/mean-reversion режим |
| `add_market_entropy(df, period=50, bins=5)` | `ent_norm` | ✅ Нормированная энтропия распределения доходностей окна (0 — порядок, 1 — шум) |
| `add_trend_r2(df, period=50)` | `tr2_r2, tr2_slope_pct` | ✅ R² линейного тренда окна + наклон в % от средней цены за бар |
| `add_return_zscore(df, period=50)` | `rz_value, rz_extreme` | ✅ Z-score доходности по фону ПРЕДЫДУЩИХ баров (shift(1)) |
| `add_price_dynamics(df, period=20)` | `dyn_slope, dyn_accel` | ✅ Наклон LR close за окно и его ускорение (diff наклона) |

## `zai_smc_indicators.py` — все ✅

| Функция | Колонки | Описание |
|---|---|---|
| `add_fvg(df)` | `fvg_bull, fvg_bear, fvg_bull_mid, fvg_bear_mid` | ✅ Fair Value Gap — фиксируется строго на 3-й свече (`low[i] > high[i−2]` и наоборот) + середины гэпов |
| `add_swing_points(df, left_bars=3, memory=20)` | `smc_swing_high, smc_swing_low, smc_swing_high_last, smc_swing_low_last` | ✅ Свинг-точки с подтверждением через `left_bars` баров; `*_last` — ffill(limit=memory) |
| `add_order_blocks(df, vol_period=20, vol_mult=1.1)` | `ob_bull_top, ob_bull_bot, ob_bear_top, ob_bear_bot` | ✅ Order Blocks через FVG + объёмный фильтр |
| `add_liquidity_sweep(df, left_bars=3, memory=20)` | `sweep_up, sweep_down, sweep_level_up, sweep_level_down` | ✅ Снятие ликвидности: прокол ПОСЛЕДНЕГО подтверждённого свинга (уровень строго из прошлого) |
| `add_premium_discount(df, period=50, premium=0.7, discount=0.3)` | `pd_pos, pd_premium, pd_discount` | ✅ Premium/Discount по rolling-диапазону окна |

## `zai_volume_indicators.py` — все ✅

| Функция | Колонки | Описание |
|---|---|---|
| `add_vwap_daily(df, band=2.0)` | `vwap_value, vwap_std, vwap_up, vwap_dn` | ✅ Дневной VWAP (сброс по `ms.dt.normalize`; значение зависит только от баров ТЕКУЩЕГО дня) + σ-полосы. Требует window ≥ max баров дня в оконном тесте |
| `add_obv_net(df, period=20, sig_period=50)` | `obv_net, obv_net_sig` | ✅ Оконная дельта OBV (Σ sign(Δclose)·volume) + сигнальная SMA — замена кумулятивного CDV |
| `add_force_index(df, period=13)` | `fi_raw, fi_ma, fi_norm` | ✅ Force Index (SMA вместо EMA Элдера — ради каузальности) + нормировка |
| `add_ease_of_movement(df, period=14)` | `eom_raw, eom_ma` | ✅ Ease of Movement (Δmid·range/volume; нулевой объём → 0) |
| `add_relative_volume(df, period=20, z_spike=2.0)` | `rvol_ratio, rvol_z, rvol_spike` | ✅ Относительный объём/z-score по фону ПРЕДЫДУЩИХ баров (shift(1)) |

## `zai_vsa_indicators.py` — все ✅ (фоны объёма/спреда — shift(1))

| Функция | Колонки | Описание |
|---|---|---|
| `add_effort_result(df, period=20)` | `evr_effort, evr_result, evr_ratio` | ✅ Effort vs Result: объём к фону / размах к фону / отношение |
| `add_stopping_volume(df, period=20, vol_mult=1.5, spread_mult=1.3)` | `sv_close_pos, sv_up_climax, sv_down_climax, sv_stopping` | ✅ Позиция закрытия в диапазоне бара + кульминации/стоп-объём |
| `add_no_demand_supply(df, period=20, vol_k=0.7)` | `nds_low_vol, nds_no_demand, nds_no_supply` | ✅ No Demand / No Supply: направленные бары на низком объёме |
| `add_climax_churn(df, period=20, vol_q=0.9, spread_k=0.5)` | `churn_vol_hi, churn_bar, churn_dir` | ✅ Climax Churn: объём в верхнем квантиле фона при малом spread |
| `add_volume_absorption(df, period=20, vol_mult=1.5, lookback=10)` | `abs_at_top, abs_at_bottom, abs_sign` | ✅ Поглощение объёмом на локальных экстремумах |

## `zai_arb_indicators.py` — все ✅; сигнатура `(df1, df2, ...) -> df1`, dfs должны быть выровнены по строкам

| Функция | Колонки | Описание |
|---|---|---|
| `add_pair_zscore(df1, df2, window=145, kind='log')` | `pz_spread, pz_zscore` | ✅ Скользящий Z-score спреда пары (log/pct) |
| `add_pair_beta_spread(df1, df2, window=100)` | `pb_beta, pb_spread, pb_spread_z` | ✅ Скользящая бета + хеджированный остаток (прогрев 2×window) |
| `add_pair_corr_regime(df1, df2, window=100)` | `pcr_corr, pcr_phi, pcr_half_life` | ✅ Корреляция пары, AR(1)-phi, полупериод mean-reversion |
| `add_pair_spread_oscillators(df1, df2, window=20, rsi_period=14, n_std=2.0)` | `pso_spread, pso_mid, pso_up, pso_dn, pso_rsi` | ✅ BB + SMA-RSI на %-спреде пары |

## `help_indicators.py` (7 add_* + 2 get_*)

| Функция | Колонки | Описание |
|---|---|---|
| `add_over_bb(df)` | `over_bbu, over_bbd` | ✅ Выход close за границы BB |
| `add_attached_bb(df)` | `bbu_attached, bbd_attached, attached_change` | ✅ BB-границы, «прикреплённые» к цене (row-wise через get_attached_bb) |
| `add_big_volume(df, period=20, multiplier=1)` | `sma_volume, is_big` | ✅ Большой объём (SMA-фон + множитель) |
| `add_sc_and_buffer(df, top='max_hb', bottom='min_hb', divider=10)` | `spred_channel, buffer` | ✅ Ширина канала и её десятая часть (буфер) |
| `add_buffer_add(df, top='max_hb', bottom='min_hb', divider=10)` | `top_buff, bottom_buff` | ✅ Границы канала, расширенные на буфер |
| `add_buffer_sub(df, top='max_hb', bottom='min_hb', divider=10)` | `top_buff, bottom_buff` | ✅ Границы канала, суженные на буфер |
| `add_ideal_pos(df)` | `ideal_enter, ideal_pos` | ⚠️ «Идеальная позиция» по зигзагу-репейнту — разметка ground truth для supervised-ML (требует `add_dzz_peaks`); в бой не использовать |
| `get_attached_bb(row, df)` / `get_change_attached_bb(row, df)` | — | get_*-хелперы по строке |

## `other_indicators.py` (2 add_*)

| Функция | Колонки | Описание |
|---|---|---|
| `add_vangerchik(df)` | `max_vg, min_vg` | ✅ Внутренние границы канала (max_hb/min_hb ± diff/10); каузальность наследуется от `max_hb/min_hb` |
| `add_zigzag_stair(df, period=20, deviation=0.05)` | `stair` | ⚠️ Симметричное окно экстремума `[i−period, i+period]` (смотрит вперёд) + ffill |

## `notdone_indicators.py` — черновики

| Функция | Колонки | Описание |
|---|---|---|
| `add_some(df, percent_threshold=0.3, period=55)` | `wzp1..4 (заглушки), diff_pct` | ✅ Черновик: %-изменение close + заготовка колонок wzp (не для боя) |

## `fix_params.py` (4 fix_*) — не индикаторы, нормировка периодов под бюджет `max_period`

`fix_supertrend_params(period, multiplier, max_period)`, `fix_two_periods(period1, period2, max_period)`,
`fix_two_periods_hm(period1, period2, max_period)`, `fix_three_periods_hm(period1, period2, period3, max_period)`
— корректируют/перераспределяют периоды параметров стратегий (для Optuna-групп), df не принимают.

## `help_dtypes/actions_cls.py` — не индикаторы

`OrderCords` (dataclass заявки легаси VT-клик-робота) и `OrderManager` (`get_spred_orders(fg, ...)` —
список `OrderCords`; в текущем CSTrader не исполняется).

---

### Краткий свод по каузальности

- **Все 30 функций `zai_*`** — ✅ строго каузальны (гарантия конвенций в докстрингах модулей, §7/§11.2).
- 🔶 ewm/рекурсивные: `add_rsi_tw, add_ema, add_macd, add_kama, add_keltner_channel, add_rvi, add_chaikin_volatility, add_parabolic_sar, add_supertrend` (classic); `add_exp_pdfc` (pva); `add_CDV` (vsa, cumsum).
- ⚠️ заглядывание: `add_fractals, add_pivot_points_by_bars` (classic); `add_zigzag_stair` (other); `add_ideal_pos` (help, разметка); `add_dynamic_zigzag, add_dzz_peaks, add_zigzag180826, add_dzz_line_channel, add_percent_zz190826` (zigzag, bfill/shift(-k)).
- ♻️ repaint-семейство зигзагов: всё `zigzag_indicators.py`, кроме оконных версий `add_zigzag_window_260926` / `add_window_zigzag190826` / `add_zigzag_window_210926` и надстроек над ними (levels/pattern18/means `*_wzz*`, `*_zzw*`) — они ✅.
