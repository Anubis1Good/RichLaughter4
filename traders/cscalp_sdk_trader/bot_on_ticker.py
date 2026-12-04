from strategies.BaseTE import BaseTE
from strategies.helpTEs.helpTE import TestTE, CloseAllTE, InspectorTE
from strategies.all_tes import *

# Формат записи:
# 'TICKER': (StrategyClass, params_tuple, mode)
bot_on_ticker = {
    'LiteInvest:stockLI': {
        # ------------WORK-----------
        # 30.11.26 -10.5 z
        # 'AFLT': (UTE9_TRACKER,(None,22,174,5.5,0.12,175,37,200,5,),None),
        # 30.11.26 +4.4 -7.4 +18.7 +5.3
        'ALRS': (LTE2_FENNEC,(None,22,199,2.7,11,43,33,0.7,0,),None),
        # 30.11.26 +1 +0.2 -1 +2.6
        'AQUA': (UTE9_ASTRAL,(None,19,13,7.4,0.17,),None),
        # 30.11.26 +3 +0.3 -7 -2.2
        'ASTR': (STE1_LITE,(None,14,53,2.1,0.3,31,),None),
        # 30.11.26 +0.3 +3.6 +4 -8.3
        'DATA': (LTE2_LYNX,(None,None,49,1.8,37,0.9,0,),None),
        # 30.11.26 +2 -4.1 +15.3 +7.3
        'ENPG': (PTE14_RANGER,(None,24,30,35,52,8,10,92,),None),
        # 30.11.26 +6.4 -7.7 +1.9
        'FESH': (LTE3a_LOTR,(None,None,86,5,32,200,),None),
        # 30.11.26
        # 'HYDR': (BaseTE, tuple(), None),
        # 30.11.26
        # 'IRAO': (BaseTE, tuple(), None),
        # 30.11.26 +0.2 +0.9 +4.9 -4.3
        'IVAT': (STEML2_TUNNELER,(None,7,22,'std',2.3,0.179,),None),
        # 30.11.26 -5.8 -16.5 z
        # 'MTLR': (PTE17_PHOENIX,(None,22,45,5,89,126,1,1,200,),None),
        # 30.11.26 -3.7 +2.8
        'OZPH': (UTE9_POLITICIAN,(None,None,144,0.78,8,0.45,0,195,44,),None),
        # 30.11.26 -2.5 +5 +4.1
        'RAGR': (PTE11_RAYMIYAMOTO,(None,24,22,46,1.6,4.5,89,178,'velcro','real_pedal',21,200,186,15,29,16,32,44,0,0,),None),
        # 30.11.26 -0.8 -1.4
        'RNFT': (PTE14_RWDDCr,(None,None,10,44,85,168,200,),None),
        # 30.11.26
        # 'ROSN': (BaseTE, tuple(), None),
        # 30.11.26 -3.4 +4.5 -10.9
        # 'RUAL': (UTE9_TRACKER,(None,None,5,6.5,0.23,134,153,200,18,),None),
        # 30.11.26 -4.9 +10.4 -0.7 +3.8
        'SFIN': (UTE6_SURVIVALIST,(None,None,114,132,2.8,1,6.1,5,6,0,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 30.11.26 -4.3 +1.1 -1.7
        'SNGSP': (UTE9_POLITICIAN,(None,None,81,0.67,4,0.43,0,78,15,),None),
        # 30.11.26 +2.2 +4.4 +14.6
        'SPBE': (PTE17_AIUR,(None,9,137,67,75,55,35,1,200,0.4,),None),
        # 30.11.26
        # 'T': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 30.11.26 -3.8 +4.3 +1.5
        'VTBR': (PTE26_JUNKRAT,(None,None,86,41,14,5,49,0.5,),None),

    },
    'TradeSystem:stockTS': {
        # ------------WORK-----------
        # 30.11.26 -5.4 z
        # 'AFLT': (WTE8_MOUSE,(None,9,129,44,39,177,102,179,20,40,200,0.29,),None),
        # 30.11.26 нс -10.1 н
        # 'ALRS': (UTE9_MEDIUM,(None,14,13,2.2,0.29,60,34,200,30,),None),
        # 30.11.26 +2.1 -5.1 -2.8 +3
        'AQUA': (PTE17_ZEALOT,(None,31,18,10,18,152,32,200,),None),
        # 30.11.26 -0.2 -7
        'ASTR': (PTE17_AIUR,(None,None,17,14,122,135,50,1,200,0.5,),None),
        # 30.11.26 +1 +4.6 -3 +3.9
        'DATA': (PTE11_ALICEMARASATO,(None,31,47,21,0.7,1.0,93,141,'real_wpedal','real_pedal',23,200,33,22,28,33,12,0,4,1,),None),
        # 30.11.26 +3.5 -6.9 +4 +10.4
        'ENPG': (PTE17_SELENDIS,(None,None,10,9,129,142,21,200,21,),None),
        # 30.11.26 -4.2 -4.9
        # 'FESH': (PTE4_U4,(None,68,84,146,89,200,'VC','rsi',7,0.43,),None),
        # 30.11.26
        # 'HYDR': (BaseTE, tuple(), None),
        # 30.11.26
        # 'IRAO': (BaseTE, tuple(), None),
        # 30.11.26 -5.8 +7.9 -0.5 -3.7
        'IVAT': (LTE2_FENNEC,(None,None,44,1.9,13,48,3,1.1,0,),None),
        # 30.11.26 -7.6 -10.4 н
        # 'MTLR': (LTE2_LYNX,(None,None,44,2.3,13,2.0,0,),None),
        # 30.11.26 -1.6 +1.6 -7.1 +0.6
        'OZPH': (UTE6_SURVIVALIST,(None,None,5,178,2.7,0,9.7,101,30,0,),None),
        # 30.11.26 нс нс +1.5
        'RAGR': (PTE30_ETC2,(None,None,0,16,1,1,98,155,12,151,33,22,),None),
        # 30.11.26 +0.8 +9.2 -5.1
        'RNFT': (PTE17_AIUR,(None,None,33,18,113,177,43,1,200,0.2,),None),
        # 30.11.26
        # 'ROSN': (BaseTE, tuple(), None),
        # 30.11.26 +2.5 нс -5.3 -3.2
        'RUAL': (PTE30_ETC,(None,26,1,14,1,1,46,130,148,122,21,44,),None),
        # 30.11.26 -4.3 +9.4 +4.9 +2.3
        'SFIN': (UTE9_POLITICIAN,(None,None,50,0.83,4,0.41,0,144,42,),None),
        # 30.11.26
        # 'SIBN': (BaseTE, tuple(), None),
        # 30.11.26 -2.1 +3.6 -5.9
        'SNGSP': (PTE26_JUNKRAT,(None,35,171,44,19,25,187,0.35,),None),
        # 30.11.26 +3.4 -1.7
        'SPBE': (WTE3_BATYA,(None,None,11,2.0,1,1,1,),None),
        # 30.11.26
        # 'T': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATN': (BaseTE, tuple(), None),
        # 30.11.26
        # 'TATNP': (BaseTE, tuple(), None),
        # 30.11.26 +2.9 +10.7 +5.8
        'VTBR': (PTE4_U4,(None,54,19,44,76,200,'DC','real_pedal',16,0.38,),None),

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
