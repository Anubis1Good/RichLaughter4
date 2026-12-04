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


)