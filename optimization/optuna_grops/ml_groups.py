from strategies.all_tes import *

from optimization.optuna_grops.opt_params import *
group = (    

    (
        STEML3_RAPTOR,
        [
            ['AFLT_raptor3_stocks_5m',],  # model_name
            (0.52, 0.85, 0.01),                          # prob_threshold
            (55,),                                       # period (только для обучения, в инференсе не влияет)
            (3.0,),                                      # n_std (только для обучения, в инференсе не влияет)
            (min_period,max_period,1),                                # period_dc (оптимизируем масштаб канала и объёма)
            (min_period,max_period,1),                               # period_rsi (оптимизируем период RSI)
            (min_period,half_max_period,1),                               # period_adx (оптимизируем период ADX и CHOP)
            (0,),                                        # mode_ideal (только для обучения),                                      # mode_enter (прямой или зеркальный вход)
        ]
    ),
    (
        STEML4_SMCVSA,
        [
            ['AFLT_smc_vsa_5m', ],  # model_name
            (0.45, 0.80, 0.01),            # prob_threshold
            (min_period,max_period,1),                   # period_vsa
            (min_period,max_period,1),                # period_smc
            (16,),                         # horizon (только для обучения)
            (0.006,),                      # tp_pct (только для обучения)
            (0.003,),                      # sl_pct (только для обучения),                        # mode_enter
        ]
    ),
    (
        STEML5_APEX,
        [
            [
                'apex5_stocks_hgb_071226',
                'apex5_stocks_lgbm_071226',
                'apex5_stocks_catboost_071226',
                'apex5_stocks_rf_071226',
                'apex5_stocks_dt_071226',
            ],
            (0.55, 0.85, 0.01),                          # prob_threshold
            (55,),                                       # period (только обучение)
            (3.0,),                                      # n_std (только обучение)
            (min_period, half_max_period, 1),                                  # period_fast
            (half_max_period, max_period, 1),                                 # period_slow
            (0,),                                        # mode_ideal (только обучение),                                      # mode_enter
        ]
    ),
    (
        STEML6_SOFTLOCK,
        [
            ['softlock_stocks_lgbm_071226', 'softlock_stocks_catboost_071226', 'softlock_stocks_hgb_071226'],  # model_name
            (0.55, 0.85, 0.01),          # prob_threshold
            (55,),                       # period_target (только обучение)
            (3.0,),                      # n_std_target (только обучение)
            (0,),                        # mode_ideal (только обучение)
            (min_period, max_period, 1), # period_rsi
            (min_period, max_period, 1), # period_cdv_rsi
            (min_period, max_period, 1), # period_velcro
            (min_period, max_period, 1), # period_pdl
            (min_period, max_period, 1), # period_rpdl
            (min_period, max_period, 1), # period_chop
            (min_period, half_max_period, 1), # period_adx
            (min_period, max_period, 1), # period_ii
            (min_period, max_period, 1), # period_bb
            (0.5, 3.0, 0.05),            # mult_bb,                      # mode_enter
        ]
    ),
)