"""evolution.run_evolution — точка входа нейроэволюции (порт _old_ai_ref/single_evolution_lstm.py).

Пример:
    python -m evolution.run_evolution --raw_file _data_for_tests/_temp/ALRS_5_1787768897.parquet \
        --n_individuals 60 --epochs 30 --window 200
"""

import argparse

from evolution.evolutionist import EvolutionistTE
from strategies.STEs.STE_NN import STENN_EVOLUTION


def main():
    parser = argparse.ArgumentParser(description='Нейроэволюция RL4 (порт Evolutionist4)')
    parser.add_argument('--raw_file', default='_data_for_tests/_temp/ALRS_5_1787768897.parquet',
                        help='parquet или путь к нему (данные для теста)')
    parser.add_argument('--n_individuals', type=int, default=60)
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--nn_class', default='NLSNN1', choices=['NLSNN1', 'NLSNN1_LSTM'])
    parser.add_argument('--hidden_archs', default='64,32', help='скрытые слои через запятую')
    parser.add_argument('--sequence_length', type=int, default=20, help='длина окна LSTM')
    parser.add_argument('--window', type=int, default=200, help='окно CheckTETrader (>= прогрев признаков + 10)')
    parser.add_argument('--fee', type=float, default=0.0002)
    parser.add_argument('--ticker', default='Test')
    parser.add_argument('--kind_test', type=int, default=0, choices=[0, 1], help='0 - faster, 1 - window')
    parser.add_argument('--metric', default='total_fee_per', choices=['total_fee_per', 'total_abs_fee'])
    parser.add_argument('--dd_penalty', type=float, default=0.5, help='штраф fitness за 1%% просадки')
    parser.add_argument('--lower_limit', type=int, default=25, help='минимум сделок особи')
    parser.add_argument('--upper_limit', type=int, default=None)
    parser.add_argument('--use_pos', type=int, default=1, help='включать позицию во вход сети (0/1)')
    parser.add_argument('--enter_thr', type=float, default=0.25,
                        help='порог вероятности входа (равномерный softmax = 0.2)')
    parser.add_argument('--exit_thr', type=float, default=0.25)
    parser.add_argument('--min_margin', type=float, default=0.0)
    parser.add_argument('--mutation_rate', type=float, default=0.15)
    parser.add_argument('--mutation_scale', type=float, default=0.1)
    parser.add_argument('--structure_mutation_prob', type=float, default=0.05)
    parser.add_argument('--init_population_dir', default=None, help='папка с .pth для старта популяции')
    parser.add_argument('--n_jobs', default=1, help="число процессов или 'auto'")
    parser.add_argument('--step_save', type=int, default=5)
    parser.add_argument('--save_positive_only', type=int, default=1)
    parser.add_argument('--run_name', default=None)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()

    hidden_archs = tuple(int(x) for x in str(args.hidden_archs).replace(' ', '').split(',') if x)

    evo = EvolutionistTE(
        n_individuals=args.n_individuals,
        raw_file=args.raw_file,
        strategy_class=STENN_EVOLUTION,
        nn_class=args.nn_class,
        hidden_archs=hidden_archs,
        lstm_sequence_length=args.sequence_length,
        param={'enter_thr': args.enter_thr, 'exit_thr': args.exit_thr, 'min_margin': args.min_margin},
        use_pos=bool(args.use_pos),
        ticker=args.ticker,
        fee=args.fee,
        window=args.window,
        kind_test=args.kind_test,
        metric=args.metric,
        dd_penalty=args.dd_penalty,
        lower_limit=args.lower_limit,
        upper_limit=args.upper_limit,
        mutation_rate=args.mutation_rate,
        mutation_scale=args.mutation_scale,
        structure_mutation_prob=args.structure_mutation_prob,
        init_population_dir=args.init_population_dir,
        n_jobs=args.n_jobs,
        step_save=args.step_save,
        save_positive_only=bool(args.save_positive_only),
        run_name=args.run_name,
        seed=args.seed,
    )
    evo.evolution(args.epochs)


if __name__ == '__main__':
    main()
