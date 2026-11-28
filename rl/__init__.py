"""rl — RL-контур RichLaughter4: DQN-агент + торговая среда (порт _old_ai_ref/QEnv1 + QAgent1).

Q-таблицы старого проекта заменены нейросетевым DQN / Double DQN (PyTorch) с
Replay Buffer и Target Network; дискретное состояние (булевы флаги GLTA 2^n) —
непрерывным строго каузальным вектором признаков (evolution/features.py) + позиция
агента pos + нереализованная дельта. Авторские идеи награждения/штрафов QEnv1
(комиссии за открытие/закрытие/переворот, бонус r_for_action за «удержание»
сигнала) сохранены в rl/env.py.

Модули:
    state.py     — пространство действий, сборка вектора состояния (features + pos + delta)
    env.py       — EnvBase / TradeEnvDQN (порт QEnv1)
    dqn_agent.py — ReplayBuffer + DQNAgent (Double DQN, Target Network)
    utils.py     — decay_schedule (порт _old_ai_ref/greeks.py)
    train_rl.py  — пайплайн обучения, веса в rl/saved_models/

Стратегия боя: STERL_DQN (strategies/STEs/STE_RL.py), контракт BaseTE.
"""

from rl.state import DELTA_SCALE_DEFAULT, RL_ACTIONS, build_rl_state, rl_state_dim
from rl.env import EnvBase, TradeEnvDQN
from rl.dqn_agent import DQNAgent, ReplayBuffer
from rl.utils import decay_schedule

__all__ = [
    'RL_ACTIONS', 'DELTA_SCALE_DEFAULT', 'build_rl_state', 'rl_state_dim',
    'EnvBase', 'TradeEnvDQN', 'DQNAgent', 'ReplayBuffer', 'decay_schedule',
]
