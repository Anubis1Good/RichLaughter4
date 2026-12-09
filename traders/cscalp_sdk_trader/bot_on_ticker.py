from strategies.BaseTE import BaseTE
from strategies.helpTEs.helpTE import TestTE, CloseAllTE, InspectorTE
from strategies.all_tes import *

# Формат записи:
# 'TICKER': (StrategyClass, params_tuple, mode)
bot_on_ticker = {
    'LiteInvest:stockLI': {
        # ------------WORK-----------
        # 08.12.26 -5.6
        'AFLT': (STEML6_SOFTLOCK,(None,None,'softlock_stocks_catboost_071226',0.63,55,3.0,0,179,163,51,105,35,60,58,41,80,2.65,),None),
        # 07.12.26 -1.7
        'ALRS': (UTE6_SURVIVALIST,(None,None,8,16,2.2,1,1.4,57,39,0,),None),
        # 08.12.26 нс
        'AQUA': (PTE30_ETC,(None,None,1,15,1,1,51,113,92,37,76,34,),None),
        # 06.12.26 -7.7
        # 'ASTR': (LTE2_HOTS,(None,20,27,1.4,5,31,9,0,),None),
        # 07.12.26 +12.2
        'DATA': (STEML3_RAPTOR,(None,None,'0512_raptor3_stocks_5m',0.65,55,3.0,14,184,57,0,),None),
        # 08.12.26 -3.1
        'ENPG': (LTE2_HOTS,(None,None,16,2.2,8,47,21,1,),None),
        # 07.12.26 +11.1
        'FESH': (STEML3_RAPTOR,(None,None,'AFLT_raptor3_stocks_5m',0.68,55,3.0,9,14,44,0,),None),
        # 07.12.26 +1.8
        'HYDR': (LTE2_FENNEC,(None,None,127,2.1,12,36,6,1.4,1,),None),
        # 30.11.26
        # 'IRAO': (BaseTE, tuple(), None),
        # 30.11.26 +0.2 +0.9 +4.9 -4.3 -22
        # 'IVAT': (STEML2_TUNNELER,(None,7,22,'std',2.3,0.179,),None),
        # 07.12.26 -15.7
        'MTLR': (UTE9_TRACKER,(None,24,10,4.8,0.05,116,12,200,27,),None),
        # 30.11.26 -3.7 +2.8 +1.9
        # 'OZPH': (UTE9_POLITICIAN,(None,None,144,0.78,8,0.45,0,195,44,),None),
        # 30.11.26 -2.5 +5 +4.1 -2.4
        # 'RAGR': (PTE11_RAYMIYAMOTO,(None,24,22,46,1.6,4.5,89,178,'velcro','real_pedal',21,200,186,15,29,16,32,44,0,0,),None),
        # 07.12.26 -8.8
        'RNFT': (UTE9_TRACKER,(None,None,124,5.1,0.07,170,120,200,3,),None),
        # 08.12.26 -3
        'ROSN': (PTE17_ALDERA,(None,None,5,9,37,35,16,200,93,4,),None),
        # 06.12.26 -5.4
        # 'RUAL': (LTE2_FENNEC,(None,18,34,2.3,25,48,5,0.5,0,),None),
        # 30.11.26 -4.9 +10.4 -0.7 +3.8 +3.6 +4.2
        'SFIN': (UTE6_SURVIVALIST,(None,None,114,132,2.8,1,6.1,5,6,0,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 07.12.26 +2.6
        'SNGSP': (PTE17_ALDERA,(None,None,13,10,29,19,19,200,106,35,),None),
        # 30.11.26 +2.2 +4.4 +14.6 -16.9
        # 'SPBE': (PTE17_AIUR,(None,9,137,67,75,55,35,1,200,0.4,),None),
        # 30.11.26
        # 'T': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 07.12.26 -8.5
        'VKCO': (PTE17_SELENDIS,(None,None,11,5,42,194,8,200,139,),None),
        # 30.11.26 -3.8 +4.3 +1.5 -4 -5.1
        'VTBR': (PTE26_JUNKRAT,(None,None,86,41,14,5,49,0.5,),None),

    },
    'TradeSystem:stockTS': {
        # ------------WORK-----------
        # 06.12.26 +3.1 -1.9
        'AFLT': (PTE14_RWDDCr,(None,None,8,30,183,134,200,),None),
        # 08.12.26 +11.2
        'ALRS':  (LTE1_PIN,(None,12,9,6,42,3,),None),
        # 30.11.26 +2.1 -5.1 -2.8 +3 +1.2 -4
        'AQUA': (PTE17_ZEALOT,(None,31,18,10,18,152,32,200,),None),
        # 06.12.26 -4.1
        # 'ASTR': (LTE2_DRINKER,(None,13,91,2.1,130,46,35,0,),None),
        # 30.11.26 +1 +4.6 -3 +3.9 +0.7 +21.8
        'DATA': (PTE11_ALICEMARASATO,(None,31,47,21,0.7,1.0,93,141,'real_wpedal','real_pedal',23,200,33,22,28,33,12,0,4,1,),None),
        # 07.12.26 +2
        'ENPG': (UTE9_MEDIUM,(None,None,13,3.0,0.16,32,75,200,43,),None),
        # 06.12.26 -2.6 +8.9
        'FESH': (UTE6_SURVIVALIST,(None,55,22,34,2.2,1,4.7,100,5,0,),None),
        # 08.12.26 -8.9
        'HYDR':  (STEML2_TUNNELER,(None,40,68,'std',0.9,0.455,),None),
        # 30.11.26
        # 'IRAO': (BaseTE, tuple(), None),
        # 06.12.26 -22.9
        # 'IVAT': (PTE17_AIUR,(None,None,5,9,172,73,31,1,200,0.9,),None),
        # 07.12.26 -19.9
        'MTLR': (UTE9_ASTRAL,(None,None,10,9.4,0.16,),None),
        # 30.11.26 -1.6 +1.6 -7.1 +0.6 -2.9
        # 'OZPH': (UTE6_SURVIVALIST,(None,None,5,178,2.7,0,9.7,101,30,0,),None),
        # 30.11.26 нс нс +1.5 -7.6
        # 'RAGR': (PTE30_ETC2,(None,None,0,16,1,1,98,155,12,151,33,22,),None),
        # 07.12.26 +2
        'RNFT':  (LTE2_HOTS,(None,None,170,3.0,10,37,20,0,),None),
        # 08.12.26 -1
        'ROSN': (PTE17_ZEALOT,(None,51,19,5,158,145,22,200,),None),
        # 06.12.26 -5.6
        # 'RUAL': (PTE17_AIUR,(None,None,168,5,196,102,49,1,200,0.6,),None),
        # 30.11.26 -4.3 +9.4 +4.9 +2.3 +1.8 +3
        'SFIN': (UTE9_POLITICIAN,(None,None,50,0.83,4,0.41,0,144,42,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 08.12.26 -1.8
        'SNGSP': (WTE3_BATYA,(None,None,19,2.4,1,1,1,),None),
        # 30.11.26 +3.4 -1.7 -13
        # 'SPBE': (WTE3_BATYA,(None,None,11,2.0,1,1,1,),None),
        # 30.11.26
        # 'T': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 08.12.26 -16.6
        'VKCO': (STEML6_SOFTLOCK,(None,None,'softlock_stocks_lgbm_071226',0.62,55,3.0,0,74,60,92,148,159,48,26,70,13,2.0,),None),
        # 08.12.26 -2.2
        'VTBR': (PTE17_ALDERA,(None,None,15,9,117,52,1,200,90,42,),None),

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
