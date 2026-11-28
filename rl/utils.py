"""rl.utils — вспомогательные функции RL-контура.

decay_schedule — прямой порт _old_ai_ref/greeks.py (использовался QAgent1 для
расписаний alpha/epsilon): логарифмически спадающая последовательность от
init_value к min_value за decay_ratio * max_steps шагов, далее плато.
"""

import numpy as np


def decay_schedule(init_value: float, min_value: float, decay_ratio: float,
                   max_steps: int, log_start: float = -2, log_base: float = 10) -> np.ndarray:
    decay_steps = int(max_steps * decay_ratio)
    rem_steps = max_steps - decay_steps

    values = np.logspace(log_start, 0, decay_steps, base=log_base, endpoint=True)[::-1]
    values = (values - values.min()) / (values.max() - values.min())
    values = (init_value - min_value) * values + min_value
    values = np.pad(values, (0, rem_steps), 'edge')
    return values
