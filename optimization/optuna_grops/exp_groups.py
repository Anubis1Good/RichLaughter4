from strategies.all_tes import *

from optimization.optuna_grops.opt_params import *
group = (    
    # (
    #     STE1_LITE, 
    #     [
    #         (min_period,max_period,1),
    #         (0.5,3,0.1),
    #         (0.1,1,0.1),
    #         (min_period,max_period,1),
    #     ]
    # ),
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