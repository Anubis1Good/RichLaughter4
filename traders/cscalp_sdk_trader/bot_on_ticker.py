from strategies.BaseTE import BaseTE
from strategies.helpTEs.helpTE import TestTE, CloseAllTE, InspectorTE
from strategies.all_tes import *

# Формат записи:
# 'TICKER': (StrategyClass, params_tuple, mode)
bot_on_ticker = {
    'LiteInvest:stockLI': {
        # ------------WORK-----------
        # 08.12.26 -5.6 +7.7
        'AFLT': (STEML6_SOFTLOCK,(None,None,'softlock_stocks_catboost_071226',0.63,55,3.0,0,179,163,51,105,35,60,58,41,80,2.65,),None),
        # 07.12.26 -1.7 +3.9
        'ALRS': (UTE6_SURVIVALIST,(None,None,8,16,2.2,1,1.4,57,39,0,),None),
        # 08.12.26 нс +3.1
        'AQUA': (PTE30_ETC,(None,None,1,15,1,1,51,113,92,37,76,34,),None),
        # 06.12.26 -7.7
        # 'ASTR': (LTE2_HOTS,(None,20,27,1.4,5,31,9,0,),None),
        # 07.12.26 +12.2 +18.8
        'DATA': (STEML3_RAPTOR,(None,None,'0512_raptor3_stocks_5m',0.65,55,3.0,14,184,57,0,),None),
        # 11.12.26 +0.9
        'ENPG': (UTE9_ASTRAL,(None,40,11,1.4,0.12,),None),
        # 07.12.26 +11.1 -19.3
        'FESH': (STEML3_RAPTOR,(None,None,'AFLT_raptor3_stocks_5m',0.68,55,3.0,9,14,44,0,),None),
        # 07.12.26 +1.8 -3.3
        'HYDR': (LTE2_FENNEC,(None,None,127,2.1,12,36,6,1.4,1,),None),
        # 11.12.26 +2.1
        'IRAO': (LTE1_IGOGOSHA2,(None,None,94,16,'%d',24,0.38,11,200,),None),
        # 30.11.26 +0.2 +0.9 +4.9 -4.3 -22
        # 'IVAT': (STEML2_TUNNELER,(None,7,22,'std',2.3,0.179,),None),
        # 07.12.26 -15.7
        # 'MTLR': (UTE9_TRACKER,(None,24,10,4.8,0.05,116,12,200,27,),None),
        # 30.11.26 -3.7 +2.8 +1.9
        # 'OZPH': (UTE9_POLITICIAN,(None,None,144,0.78,8,0.45,0,195,44,),None),
        # 11.12.26 +0
        'RAGR': (STEML6_SOFTLOCK,(None,None,'softlock_stocks_lgbm_071226',0.61,55,3.0,0,91,33,83,97,6,114,82,39,92,2.7,),None),
        # 11.12.26 -5.1
        'RNFT': (PTE14_RWDDCr,(None,None,10,37,97,48,200,),None),
        # 11.12.26 +1.6
        'ROSN': (PTE11_RAYMIYAMOTO,(None,25,50,24,0.9,0.8,49,178,'uo','uo',5,200,117,83,46,50,8,11,0,18,),None),
        # 11.12.26 +2.2
        'RUAL': (WTE8_MOUSE,(None,30,74,20,34,12,158,174,7,73,200,0.4,),None),
        # 30.11.26 -4.9 +10.4 -0.7 +3.8 +3.6 +4.2 -3.7
        'SFIN': (UTE6_SURVIVALIST,(None,None,114,132,2.8,1,6.1,5,6,0,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 07.12.26 +2.6 +3.3
        'SNGSP': (PTE17_ALDERA,(None,None,13,10,29,19,19,200,106,35,),None),
        # 11.12.26 -10.7
        'SPBE': (LTE1_PIN,(None,None,5,12,35,5,),None),
        # 11.12.26 -1.9
        'T': (UTE9_POLITICIAN,(None,None,85,0.44,10,0.14,0,49,24,),None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 07.12.26 -8.5 +20.2
        'VKCO': (PTE17_SELENDIS,(None,None,11,5,42,194,8,200,139,),None),
        # 30.11.26 -3.8 +4.3 +1.5 -4 -5.1 +3.1
        'VTBR': (PTE26_JUNKRAT,(None,None,86,41,14,5,49,0.5,),None),

    },
    'TradeSystem:stockTS': {
        # ------------WORK-----------
        # 11.12.26 +3.8
        'AFLT': (LTE2_LYNX,(None,22,152,0.9,121,1.4,0,),None),
        # 08.12.26 +11.2 +2.1
        'ALRS':  (LTE1_PIN,(None,12,9,6,42,3,),None),
        # 11.12.26 -1
        'AQUA': (PTE11_RAYMIYAMOTO,(None,30,32,17,2.8,3.3,146,190,'wpedal','pedal',9,200,19,81,2,9,34,11,0,13,),None),
        # 06.12.26 -4.1
        # 'ASTR': (LTE2_DRINKER,(None,13,91,2.1,130,46,35,0,),None),
        # 30.11.26 +1 +4.6 -3 +3.9 +0.7 +21.8 -3
        'DATA': (PTE11_ALICEMARASATO,(None,31,47,21,0.7,1.0,93,141,'real_wpedal','real_pedal',23,200,33,22,28,33,12,0,4,1,),None),
        # 11.12.26 +1
        'ENPG': (PTE14_RANGER,(None,24,30,35,52,8,10,92,),None),
        # 06.12.26 -2.6 +8.9 -3.6
        'FESH': (UTE6_SURVIVALIST,(None,55,22,34,2.2,1,4.7,100,5,0,),None),
        # 11.12.26 +7.7
        'HYDR':  (PTE17_PHOENIX,(None,24,70,22,179,118,34,0,200,),None),
        # 11.12.26 +2.5
        'IRAO': (PTE14_RENEGADE,(None,None,8,49,138,24,13,65,),None),
        # 06.12.26 -22.9
        # 'IVAT': (PTE17_AIUR,(None,None,5,9,172,73,31,1,200,0.9,),None),
        # 07.12.26 -19.9
        # 'MTLR': (UTE9_ASTRAL,(None,None,10,9.4,0.16,),None),
        # 30.11.26 -1.6 +1.6 -7.1 +0.6 -2.9
        # 'OZPH': (UTE6_SURVIVALIST,(None,None,5,178,2.7,0,9.7,101,30,0,),None),
        # 11.12.26 +5.1
        'RAGR': (PTE11_RAYMIYAMOTO,(None,24,22,46,1.6,4.5,89,178,'velcro','real_pedal',21,200,186,15,29,16,32,44,0,0,),None),
        # 07.12.26 +2 -6.4
        'RNFT':  (LTE2_HOTS,(None,None,170,3.0,10,37,20,0,),None),
        # 08.12.26 -1 -1.2
        'ROSN': (PTE17_ZEALOT,(None,51,19,5,158,145,22,200,),None),
        # 11.12.26 +3.7
        'RUAL': (LTE3a_LOTR,(None,29,179,31,31,200,),None),
        # 30.11.26 -4.3 +9.4 +4.9 +2.3 +1.8 +3 -7.8
        'SFIN': (UTE9_POLITICIAN,(None,None,50,0.83,4,0.41,0,144,42,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 11.12.26 +2.8
        'SNGSP': (PTE26_JUNKRAT,(None,None,104,28,45,22,165,0.35,),None),
        # 11.12.26 +8.1
        'SPBE': (UTE9_GRAVY2,(None,None,54,0.37,10,0.34,0.35,0,),None),
        # 11.12.26 +4.6
        'T': (WTE4_DOG,(None,120,92,49,),None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 11.12.26 +11.3
        'VKCO': (PTE17_AIUR,(None,None,194,121,112,9,32,1,200,0.3,),None),
        # 08.12.26 -2.2
        # 'VTBR': (PTE17_ALDERA,(None,None,15,9,117,52,1,200,90,42,),None),

    },
    # Второй счет (бывшие AFLT2, ALRS2 и т.д.):
    'LiteInvest:stockLI_2': {
        # 'APTK': (InspectorTE, tuple(), None),
        # 'SBER': (InspectorTE, tuple(), None),
        # 'AFLT': (PTE2_DDCrWork_level_test, (None, None, 40), None),
    },
}


def init_trader(slot: str, ticker: str):
    slot_cfg = bot_on_ticker.get(slot, {})
    if ticker in slot_cfg:
        return slot_cfg[ticker]
    return (BaseTE, tuple(), None)
