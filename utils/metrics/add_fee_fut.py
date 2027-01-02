import pandas as pd
import re

dollar_step = 8.1
fee1x = 0.18

futures_fee_funcs = {
    'base': lambda total, lots: total - lots * fee1x,
    r'.*BR..*': lambda total, lots: total * 100 * dollar_step - lots * fee1x,
    r'.*ED.*': lambda total, lots: total * 10000 * dollar_step - lots * fee1x,
    r'.*EURRUBF.*': lambda total, lots: total * 1000 - lots * fee1x,
    r'.*IMOEXF': lambda total, lots: total * 10 - lots * fee1x,
    r'.*MM..*': lambda total, lots: total * 10 - lots * fee1x,
    r'.*NG..*': lambda total, lots: total * 1000 * dollar_step - lots * fee1x,
    r'.*RM..*': lambda total, lots: total * 2 * dollar_step - lots * fee1x,
    r'.*RI..*': lambda total, lots: total * 2 * dollar_step * 0.1 - lots * fee1x,
    r'.*CNYRUBF.*': lambda total, lots: total * 1000 - lots * fee1x,
    r'.*CR..*': lambda total, lots: total * 1000 - lots * fee1x,
    r'.*GD..*': lambda total, lots: total * 10 * dollar_step - lots * fee1x,
    r'.*USDRUBF.*': lambda total, lots: total * 1000 - lots * fee1x,
    r'.*SV..*': lambda total, lots: total * 100 * dollar_step - lots * fee1x,
    r'.*PD..*': lambda total, lots: total * 10 * dollar_step - lots * fee1x,
    r'.*PT..*': lambda total, lots: total * 10 * dollar_step - lots * fee1x,
    r'.*UC..*': lambda total, lots: total * 1000 * 10.94 - lots * fee1x,
    r'.*SF..*': lambda total, lots: total * 10 * dollar_step - lots * fee1x,
    r'.*NA..*': lambda total, lots: total * dollar_step * 0.1 - lots * fee1x,
    r'.*CC..*': lambda total, lots: total * 10 - lots * fee1x,
    r'.*SBERF.*': lambda total, lots: total * 100 - lots * fee1x,
    r'.*GAZPF.*': lambda total, lots: total * 100 - lots * fee1x,
    r'.*IB..*': lambda total, lots: total * 10 * dollar_step - lots * fee1x,
}


# tests = ('BR','BRQ5','5BRQ5','5_BRQ5','BQR5','BRU5','BRQ51')
def get_fut_fee(name):
    for fff in futures_fee_funcs:
        if re.match(fff,name):
            return futures_fee_funcs[fff]
    return futures_fee_funcs['base']

# for t in tests:
#     print(t,get_func_vtb_fee(t)(10,10))
# print(get_func_vtb_fee('RMU5'))