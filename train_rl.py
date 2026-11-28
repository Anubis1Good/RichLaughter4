"""rl.train_rl — пайплайн обучения DQN-агента (порт идеи _old_ai_ref/single_train_rl.py).

Пример:
    python -m rl.train_rl --raw_file _data_for_tests/_temp/ALRS_5_1787768897.parquet \
        --n_episodes 50 --run_name my_run

Веса и конфиг сохраняются в rl/saved_models/<run_name>/ (best.pth по награде эпизода,
latest.pth, *_target.pth, train_report.json). Готовая модель грузится стратегией
STERL_DQN (strategies/STEs/STE_RL.py) и оценивается CheckTETrader.
"""

import argparse

from rl.dqn_agent import DQNAgent
from rl.env import TradeEnvDQN
from rl.state import DELTA_SCALE_DEFAULT


def main():
    parser = argparse.ArgumentParser(description='Обучение DQN-агента RL4 (порт single_train_rl.py)')
    parser.add_argument('--raw_file', default='_data_for_tests/_temp/ALRS_5_1787768897.parquet')
    parser.add_argument('--n_episodes', type=int, default=50)
    parser.add_argument('--hidden_layers', default='64,32')
    parser.add_argument('--fee', type=float, default=0.0002)
    parser.add_argument('--r_for_action', type=float, default=0.01,
                        help='бонус за сигнал-удержание (порт r_for_action QEnv1)')
    parser.add_argument('--use_pos', type=int, default=1, help='позиция во входе сети (0/1)')
    parser.add_argument('--use_delta', type=int, default=1, help='нереализованная дельта во входе (0/1)')
    parser.add_argument('--delta_scale', type=float, default=DELTA_SCALE_DEFAULT)
    parser.add_argument('--gamma', type=float, default=0.95)
    parser.add_argument('--lr', type=float, default=1e-3)
    parser.add_argument('--batch_size', type=int, default=64)
    parser.add_argument('--buffer_size', type=int, default=50000)
    parser.add_argument('--buffer_warmup', type=int, default=500)
    parser.add_argument('--train_every', type=int, default=1)
    parser.add_argument('--sync_every', type=int, default=1000)
    parser.add_argument('--double_dqn', type=int, default=1, help='1 - Double DQN, 0 - классический DQN')
    parser.add_argument('--init_epsilon', type=float, default=1.0)
    parser.add_argument('--min_epsilon', type=float, default=0.05)
    parser.add_argument('--epsilon_decay_ratio', type=float, default=0.9)
    parser.add_argument('--force_open_prob', type=float, default=0.05,
                        help='форс-исследование входов (порт 5%%-правила QAgent1)')
    parser.add_argument('--step_save', type=int, default=10)
    parser.add_argument('--out_dir', default='rl/saved_models')
    parser.add_argument('--run_name', default=None)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()

    hidden_layers = tuple(int(x) for x in str(args.hidden_layers).replace(' ', '').split(',') if x)

    env = TradeEnvDQN(
        args.raw_file,
        fee=args.fee,
        r_for_action=args.r_for_action,
        use_pos=bool(args.use_pos),
        use_delta=bool(args.use_delta),
        delta_scale=args.delta_scale,
    )
    print(f'Env: {len(env.df)} баров | state_dim={env.state_dim} | n_actions={env.n_actions} '
          f'| actions={env.actions} | start_i={env.start_i} | price_step={env.price_step}')

    agent = DQNAgent(
        env,
        hidden_layers=hidden_layers,
        gamma=args.gamma,
        lr=args.lr,
        batch_size=args.batch_size,
        buffer_size=args.buffer_size,
        buffer_warmup=args.buffer_warmup,
        train_every=args.train_every,
        sync_every=args.sync_every,
        double_dqn=bool(args.double_dqn),
        init_epsilon=args.init_epsilon,
        min_epsilon=args.min_epsilon,
        epsilon_decay_ratio=args.epsilon_decay_ratio,
        force_open_prob=args.force_open_prob,
        n_episodes=args.n_episodes,
        step_save=args.step_save,
        out_dir=args.out_dir,
        run_name=args.run_name,
        seed=args.seed,
    )

    history = agent.train(args.n_episodes)
    agent.save_report(history)
    print(f'\nСохранено: {agent.path} (best.pth / latest.pth / train_report.json)')


if __name__ == '__main__':
    main()
