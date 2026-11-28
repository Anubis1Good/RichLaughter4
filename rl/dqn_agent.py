"""rl.dqn_agent — нейросетевой RL-агент: DQN / Double DQN с Replay Buffer и Target Network.

Замена табличного QAgent1 (_old_ai_ref/QAgent1.py). Сохранены авторские идеи старого агента:
- расписания epsilon/alpha через decay_schedule (порт greeks.py);
- форс-исследование входов: с вероятностью force_open_prob (в QAgent1 — 5%) действие
  выбирается случайно из открытий (1/2) независимо от epsilon (только в режиме
  exploration, в greedy-инференсе стратегии выключено);
- L2-регуляризация QAgent1.update_q (lambda_ на Q-значения) -> weight_decay оптимизатора
  Adam + (в старом смысле «штраф за большие Q») — та же идея в градиентной форме;
- батчевые TD-обновления (в старом коде буфер переходов сбрасывался каждые batch_size).

Новые механизмы DQN: кольцевой Replay Buffer, отдельная Target Network с периодическим
синком, Double DQN (действие выбирает онлайн-сеть, значение берёт target-сеть).

Q-сеть — evolution.nn_models.NLSNN1 (переиспользование архитектуры нейроэволюции);
сохранение чекпоинтов — evolution.save_load.save_neural_weights (metadata несёт конфиг
признаков и параметры агента, чтобы STERL_DQN восстановил всё с весами).
"""

import copy
import json
import os
import random
from time import time
from typing import Optional

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim

from evolution.nn_models import NLSNN1
from evolution.save_load import save_neural_weights
from rl.utils import decay_schedule


class ReplayBuffer:
    """Кольцевой буфер переходов (state, action, reward, next_state, done)."""

    def __init__(self, capacity: int, state_dim: int):
        self.capacity = int(capacity)
        self.states = np.zeros((self.capacity, state_dim), dtype=np.float32)
        self.actions = np.zeros(self.capacity, dtype=np.int64)
        self.rewards = np.zeros(self.capacity, dtype=np.float32)
        self.next_states = np.zeros((self.capacity, state_dim), dtype=np.float32)
        self.dones = np.zeros(self.capacity, dtype=np.float32)
        self.ptr = 0
        self.size = 0

    def push(self, state, action, reward, next_state, done):
        i = self.ptr
        self.states[i] = state
        self.actions[i] = action
        self.rewards[i] = reward
        self.next_states[i] = next_state
        self.dones[i] = float(done)
        self.ptr = (self.ptr + 1) % self.capacity
        self.size = min(self.size + 1, self.capacity)

    def sample(self, batch_size: int):
        idx = np.random.randint(0, self.size, size=batch_size)
        return (
            self.states[idx],
            self.actions[idx],
            self.rewards[idx],
            self.next_states[idx],
            self.dones[idx],
        )


class DQNAgent:
    """DQN / Double DQN агент для TradeEnvDQN (порт идей QAgent1 на нейросети)."""

    def __init__(self,
                 env,
                 hidden_layers=(64, 32),
                 gamma: float = 0.95,
                 lr: float = 1e-3,
                 batch_size: int = 64,
                 buffer_size: int = 50000,
                 buffer_warmup: int = 500,
                 train_every: int = 1,
                 sync_every: int = 1000,
                 double_dqn: bool = True,
                 init_epsilon: float = 1.0,
                 min_epsilon: float = 0.05,
                 epsilon_decay_ratio: float = 0.9,
                 force_open_prob: float = 0.05,
                 weight_decay: float = 1e-5,
                 n_episodes: int = 100,
                 step_save: int = 10,
                 out_dir: str = 'rl/saved_models',
                 run_name: Optional[str] = None,
                 device: str = 'cpu',
                 seed: Optional[int] = None):
        if seed is not None:
            random.seed(seed)
            np.random.seed(seed)
            torch.manual_seed(seed)

        self.env = env
        self.gamma = gamma
        self.batch_size = batch_size
        self.buffer_warmup = buffer_warmup
        self.train_every = train_every
        self.sync_every = sync_every
        self.double_dqn = double_dqn
        self.force_open_prob = force_open_prob
        self.n_episodes = n_episodes
        self.step_save = step_save
        self.device = device

        # Q-сеть (онлайн) и Target Network
        self.online = NLSNN1(input_dim=env.state_dim, hidden_layers=list(hidden_layers),
                             output_dim=env.n_actions).to(device)
        self.target = copy.deepcopy(self.online).to(device)
        self.target.eval()
        self.optimizer = optim.Adam(self.online.parameters(), lr=lr, weight_decay=weight_decay)
        self.loss_fn = nn.MSELoss()
        self.buffer = ReplayBuffer(buffer_size, env.state_dim)

        # Расписания epsilon (порт QAgent1: decay_schedule + финальный eps = 0)
        self.epsilons = decay_schedule(init_epsilon, min_epsilon, epsilon_decay_ratio, n_episodes)
        self.epsilons[-1] = 0.0

        # Пути сохранения (порт путей QAgent1)
        name = run_name or f'{env.__class__.__name__}_DQN_{int(time())}'
        self.path = os.path.join(out_dir, name)
        os.makedirs(self.path, exist_ok=True)

        self._steps = 0

    # --------------------------------- политика ---------------------------------

    def select_action(self, state: np.ndarray, epsilon: float) -> int:
        """Порт select_action QAgent1: форс-исследование входов + epsilon-greedy."""
        if self.force_open_prob > 0 and np.random.rand() < self.force_open_prob:
            return int(np.random.choice((1, 2)))  # случайное открытие (как [1, 2] в QAgent1)
        if np.random.random() > epsilon:
            return self._greedy_action(state)
        return int(np.random.randint(self.env.n_actions))

    def _greedy_action(self, state: np.ndarray) -> int:
        x = torch.tensor(np.asarray(state, dtype=np.float32).flatten(),
                         dtype=torch.float32, device=self.device).unsqueeze(0)
        with torch.no_grad():
            q = self.online(x)
        return int(torch.argmax(q, dim=-1).item())

    def _sync_target(self):
        self.target.load_state_dict(self.online.state_dict())
        self.target.eval()

    # --------------------------------- обучение ---------------------------------

    def update(self) -> float:
        """Одно градиентное обновление по батчу из буфера (Double DQN)."""
        if self.buffer.size < self.buffer_warmup:
            return 0.0
        states, actions, rewards, next_states, dones = self.buffer.sample(self.batch_size)

        states_t = torch.tensor(states, dtype=torch.float32, device=self.device)
        actions_t = torch.tensor(actions, dtype=torch.int64, device=self.device).unsqueeze(1)
        rewards_t = torch.tensor(rewards, dtype=torch.float32, device=self.device)
        next_states_t = torch.tensor(next_states, dtype=torch.float32, device=self.device)
        dones_t = torch.tensor(dones, dtype=torch.float32, device=self.device)

        with torch.no_grad():
            if self.double_dqn:
                # Double DQN: действие выбирает онлайн-сеть, значение оценивает target
                next_actions = self.online(next_states_t).argmax(dim=-1, keepdim=True)
                next_q = self.target(next_states_t).gather(1, next_actions).squeeze(1)
            else:
                # классический DQN
                next_q = self.target(next_states_t).max(dim=-1).values
            target_q = rewards_t + self.gamma * next_q * (1.0 - dones_t)

        self.optimizer.zero_grad()
        pred_q = self.online(states_t).gather(1, actions_t).squeeze(1)
        loss = self.loss_fn(pred_q, target_q)
        loss.backward()
        self.optimizer.step()

        self._steps += 1
        if self._steps % self.sync_every == 0:
            self._sync_target()
        return float(loss.item())

    def train(self, n_episodes: Optional[int] = None, verbose: bool = True):
        """Основной цикл (порт QAgent1.train): эпизоды, буфер, батч-обновления, сохранение."""
        if n_episodes is None:
            n_episodes = self.n_episodes

        history = []
        best_reward = -np.inf

        for e in range(n_episodes):
            start = time()
            state = self.env.reset()
            done = False
            episode_reward = 0.0
            loss_sum, loss_n = 0.0, 0

            while not done:
                action = self.select_action(state, self.epsilons[min(e, len(self.epsilons) - 1)])
                next_state, reward, done = self.env.step(action)
                self.buffer.push(state, action, reward, next_state, done)
                episode_reward += reward
                state = next_state

                loss = self.update()
                if loss:
                    loss_sum += loss
                    loss_n += 1

            info = f'time: {time() - start:.2f}s | reward: {episode_reward:.2f} | eps: {self.epsilons[min(e, len(self.epsilons) - 1)]:.3f}'
            if verbose:
                self.env.print_info(e, info)

            tr = self.env.test_result
            history.append({
                'episode': e,
                'reward': episode_reward,
                'epsilon': float(self.epsilons[min(e, len(self.epsilons) - 1)]),
                'loss': loss_sum / loss_n if loss_n else 0.0,
                'total': tr.get('Total', 0.0),
                'total_fee_per': tr.get('Total_fee_per', 0.0),
                'count': tr.get('Count', 0),
            })

            if e % self.step_save == 0 or e == n_episodes - 1:
                self.save('latest')
            if episode_reward > best_reward:
                best_reward = episode_reward
                self.save('best')

        return history

    # --------------------------------- сохранение ---------------------------------

    def _metadata(self) -> dict:
        return {
            'kind': 'rl_dqn',
            'agent_cfg': {
                'gamma': self.gamma,
                'double_dqn': self.double_dqn,
                'force_open_prob': self.force_open_prob,
            },
            'feature_cfg': self.env.feature_cfg.to_dict(),
            'use_pos': self.env.use_pos,
            'use_delta': self.env.use_delta,
            'delta_scale': self.env.delta_scale,
            'actions': list(self.env.actions),
            'env_class': self.env.__class__.__name__,
        }

    def save(self, name: str = 'latest'):
        """Веса онлайн-сети + конфиг (evolution.save_load) + json-отчёт."""
        path = os.path.join(self.path, f'{name}.pth')
        save_neural_weights(self.online, path, self._metadata())
        self._sync_target_for_save(path)

    def _sync_target_for_save(self, path):
        # Target-сеть сохраняется рядом (для продолжения обучения / анализа)
        torch.save({'state_dict': self.target.state_dict()},
                   path.replace('.pth', '_target.pth'))

    def save_report(self, history, filename: str = 'train_report.json'):
        report = {
            'path': self.path,
            'metadata': self._metadata(),
            'history': history,
        }
        with open(os.path.join(self.path, filename), 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False, default=str)


def load_dqn_model(path: str, device: str = 'cpu'):
    """Загрузка чекпоинта DQN (веса + metadata). Возвращает (model, metadata)."""
    from evolution.save_load import load_neural_weights
    return load_neural_weights(path, device=device)
