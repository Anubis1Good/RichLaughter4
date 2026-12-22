import sys
import subprocess
from PyQt5.QtCore import QProcess
from PyQt5.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
    QLabel, QComboBox, QCheckBox, QMessageBox
)
from traders.online_sim_trader.sim_sgs import sim_pc_groups
from traders.online_sim_trader.sim_bot_on_ticker import sim_profiles


class SimControlWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('OnlineSimTrader Control')
        self.resize(450, 490)
        self.sim_process = None
        self.aux_process = None

        self.setStyleSheet("""
            QWidget { background-color: #1E242B; color: #FFFFFF; font-size: 15px; }
            QComboBox { background-color: #2B333E; padding: 8px; border-radius: 5px; }
            QCheckBox { padding: 6px; font-size: 14px; color: #D0D7DE; }
            QPushButton { background-color: #006561; color: white; padding: 12px; border-radius: 6px; font-weight: bold; }
            QPushButton:hover { background-color: #008983; }
            QLabel { background-color: #2B333E; padding: 10px; border-radius: 6px; qproperty-alignment: 'AlignCenter'; }
        """)

        layout = QVBoxLayout()

        self.status_lbl = QLabel("Статус: Остановлен")

        selectors_row = QHBoxLayout()
        self.pc_combo = QComboBox()
        self.pc_combo.addItems(list(sim_pc_groups.keys()))

        self.profile_combo = QComboBox()
        self.profile_combo.addItems(list(sim_profiles.keys()))

        self.source_combo = QComboBox()
        self.source_combo.addItems(['cscalp', 'cassandra'])
        self.source_combo.setCurrentText('cassandra')

        selectors_row.addWidget(self.pc_combo)
        selectors_row.addWidget(self.profile_combo)
        selectors_row.addWidget(self.source_combo)

        self.verbose_chk = QCheckBox("Подробный лог заявок (ORDER / CANCEL)")
        self.verbose_chk.setChecked(False)

        self.btn_toggle = QPushButton("▶ Запустить онлайн-симуляцию")
        self.btn_close_limit = QPushButton("⏳ Закрыть всё лимитками (штатно)")
        self.btn_force_x5 = QPushButton("🚨 Экстренное закрытие по рынку (x5 ком.)")
        self.btn_force_x5.setStyleSheet("background-color: #8B1E1E;")
        self.btn_report = QPushButton("📊 Собрать отчёт Excel + графики")
        self.btn_report.setStyleSheet("background-color: #2E4A7D;")
        self.btn_clean_db = QPushButton("🧹 Очистить БД от старых роботов")
        self.btn_clean_db.setStyleSheet("background-color: #4A5568;")

        layout.addWidget(self.status_lbl)
        layout.addLayout(selectors_row)
        layout.addWidget(self.verbose_chk)
        layout.addWidget(self.btn_toggle)
        layout.addWidget(self.btn_close_limit)
        layout.addWidget(self.btn_force_x5)
        layout.addWidget(self.btn_report)
        layout.addWidget(self.btn_clean_db)
        self.setLayout(layout)

        self.btn_toggle.clicked.connect(self.toggle_sim)
        self.btn_close_limit.clicked.connect(
            lambda: self.run_aux(
                'traders.online_sim_trader.run_online_sim',
                [
                    self.pc_combo.currentText(),
                    self.profile_combo.currentText(),
                    'close',
                    f'--source={self.source_combo.currentText()}',
                ]
                + (['--verbose'] if self.verbose_chk.isChecked() else []),
                "Лимитное закрытие..."
            )
        )
        self.btn_force_x5.clicked.connect(
            lambda: self.run_aux(
                'traders.online_sim_trader.force_close_sim',
                [
                    self.pc_combo.currentText(),
                    self.profile_combo.currentText(),
                    f'--source={self.source_combo.currentText()}',
                ],
                "Экстренное закрытие x5..."
            )
        )
        self.btn_report.clicked.connect(
            lambda: self.run_aux(
                'utils.processing_result.analisys_sim_db',
                [self.pc_combo.currentText(), self.profile_combo.currentText()],
                "Формирование отчёта..."
            )
        )
        self.btn_clean_db.clicked.connect(self.confirm_and_clean_db)

    def confirm_and_clean_db(self):
        pc = self.pc_combo.currentText()
        profile = self.profile_combo.currentText()
        reply = QMessageBox.question(
            self,
            'Подтверждение очистки БД',
            f"Удалить из базы 'sim_{pc}_{profile}.db' всех роботов и их сделки, которых больше нет в sim_bot_on_ticker.py?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.run_aux(
                'traders.online_sim_trader.clean_sim_db',
                [pc, profile],
                "Очистка БД от старых роботов..."
            )

    def _kill_sim_process(self):
        if self.sim_process and self.sim_process.state() != QProcess.NotRunning:
            pid = self.sim_process.processId()
            if pid > 0:
                subprocess.run(
                    ['taskkill', '/F', '/T', '/PID', str(pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
            self.sim_process.waitForFinished(2000)

    def toggle_sim(self):
        pc = self.pc_combo.currentText()
        profile = self.profile_combo.currentText()
        src = self.source_combo.currentText()
        if self.sim_process is None or self.sim_process.state() == QProcess.NotRunning:
            self.sim_process = QProcess(self)
            self.sim_process.setProcessChannelMode(QProcess.MergedChannels)
            self.sim_process.readyReadStandardOutput.connect(
                lambda: print(self.sim_process.readAllStandardOutput().data().decode('utf-8', errors='replace'), end='', flush=True)
            )
            self.sim_process.finished.connect(self.on_sim_stopped)

            args = [
                '-u', '-m', 'traders.online_sim_trader.run_online_sim',
                pc, profile, 'run', f'--source={src}',
            ]
            if self.verbose_chk.isChecked():
                args.append('--verbose')

            self.sim_process.start(sys.executable, args)
            self.btn_toggle.setText("⏹ Остановить онлайн-симуляцию")
            self.btn_toggle.setStyleSheet("background-color: #A67C00;")
            self.status_lbl.setText(f"Статус: Работает ({pc} | {profile} | {src})")
        else:
            self.status_lbl.setText("Статус: Остановка...")
            self._kill_sim_process()

    def on_sim_stopped(self):
        self.btn_toggle.setText("▶ Запустить онлайн-симуляцию")
        self.btn_toggle.setStyleSheet("background-color: #006561;")
        self.status_lbl.setText("Статус: Остановлен")

    def run_aux(self, module_name: str, args: list, label_text: str):
        self.status_lbl.setText(f"Статус: {label_text}")
        self.aux_process = QProcess(self)
        self.aux_process.setProcessChannelMode(QProcess.MergedChannels)
        self.aux_process.readyReadStandardOutput.connect(
            lambda: print(self.aux_process.readAllStandardOutput().data().decode('utf-8', errors='replace'), end='', flush=True)
        )
        self.aux_process.finished.connect(lambda: self.status_lbl.setText("Статус: Задача выполнена"))
        self.aux_process.start(sys.executable, ['-u', '-m', module_name] + args)

    def closeEvent(self, event):
        self._kill_sim_process()
        event.accept()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    win = SimControlWindow()
    win.show()
    app.exec()
