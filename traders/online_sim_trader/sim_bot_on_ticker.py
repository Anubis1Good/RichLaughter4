from strategies.all_tes import *

# Будний набор стратегий
sim_bots_single_weekdays = {
    'LiteInvest:stockLI': {
        'AFLT': [
            (UTE9_TRACKER, (None, 22, 174, 5.5, 0.12, 175, 37, 200, 5), None),
            (PTE11_RAYMIYAMOTO, (None, None, 40, 38, 4.2, 4.7, 80, 171, 's', 'uo', 14, 200, 132, 86, 10, 43, 48, 39, 0, 9), None),
            (LTE2_FENNEC, (None, None, 29, 1.8, 15, 45, 25, 0.7, 1), None),
            (WTE8_MOUSE, (None, 9, 129, 44, 39, 177, 102, 179, 20, 40, 200, 0.29), None),
            (PTE17_AIUR, (None, None, 18, 15, 22, 138, 26, 0, 200, 0.3), None),
            (WTE3_BATYA, (None, 25, 108, 1.0, 0, 1, 1), None),
            (PTE30_ETC,(15,16,0,17,1,1,41,127,142,182,42,22,),None),
            (PTE30_ETC2,(None,19,1,17,1,1,90,191,164,45,27,33,),None),
            (LTE1_LAKSAe,(None,8,69,12,),None),
            (STE1_LITE,(None,30,34,2.9,0.3,19,),None),
            (UTE6_SURVIVALIST,(None,29,189,13,3.0,1,0.8,114,8,0,),None),
            (STEML3_RAPTOR,(None,None,'AFLT_raptor3_stocks_5m',0.71,55,3.0,40,87,84,0,),None),

        ],
        'ALRS': [
            (LTE1_IGOGOSHA2,(None,None,200,104,'williams_r',5,0.05,5,200,),None),
            (UTE9_MEDIUM,(None,14,13,2.2,0.29,60,34,200,30,),None),
            (UTE9_ASTRAL,(None,22,23,9.8,0.22,),None),
            (STEML2_TUNNELER,(None,None,43,'std',1.6,0.368,),None),
            (LTE2_FENNEC,(None,22,199,2.7,11,43,33,0.7,0,),None),
            (PTE17_AIUR,(None,15,21,5,70,142,35,0,200,0.9,),None),
            (PTE30_ETC,(None,7,1,8,1,1,21,42,89,13,62,80,),None),
            (LTE1_LAKSAe,(None,5,50,15,),None),
            (PTE30_ETC2,(None,21,1,8,1,1,90,145,159,19,17,80,),None),
            (STEML3_RAPTOR,(None,21,'AFLT_raptor3_stocks_5m',0.82,55,3.0,5,143,35,0,),None),
        ],
    },
}

sim_bots_pair_weekdays = {
    'LiteInvest:stockLI': [
        # ('TATN_TATNP', {'TATN': 1, 'TATNP': 1}, 5, (UTEP1_SPARTACUS, ('TATNP', 0.15, 0.02, 120, 10, 'close', False, 0, 18, 40), None)),
    ],
}

# Выходной набор стратегий
sim_bots_single_weekends = {
    'LiteInvest:stockLI': {
        'AFLT': [],
        'SBER': [],
    },
}

sim_bots_pair_weekends = {
    'LiteInvest:stockLI': [],
}

# Единый реестр профилей (подтягивается в UI и определяет имя файла БД: dbs/sim_<PC>_<PROFILE>.db)
sim_profiles = {
    'WEEKDAYS': {
        'single': sim_bots_single_weekdays,
        'pair': sim_bots_pair_weekdays,
    },
    'WEEKENDS': {
        'single': sim_bots_single_weekends,
        'pair': sim_bots_pair_weekends,
    },
}
