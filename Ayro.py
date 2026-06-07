import sys
import os
import time
import threading
import json
import requests
import shutil
import subprocess
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QListWidget, QPushButton, QLabel,
    QVBoxLayout, QHBoxLayout, QWidget, QMessageBox, QInputDialog, QComboBox
)
from pynput.mouse import Controller, Button
from pynput import keyboard

mouse = Controller()

# Получаем текущую директорию приложения или папку exe
def get_app_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    else:
        return os.path.dirname(os.path.abspath(__file__))

APP_DIR = get_app_dir()
MACROS_PATH = os.path.join(APP_DIR, "macros.json")
HOTKEY_PATH = os.path.join(APP_DIR, "macro_hotkey.json")
APP_VERSION = "1.0.0"  # Текущая версия программы (обновляйте при релизах)

# GitHub настройки (замените на свои)
GITHUB_USER = "ayr0t3lla"
GITHUB_REPO = "AyroClick"
GITHUB_API_LATEST_RELEASE = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/releases/latest"

class MacroStep:
    def __init__(self, action, params):
        self.action = action
        self.params = params

    def __str__(self):
        if self.action == "Delay":
            return f"Задержка {self.params} мс"
        elif self.action == "Hold Click":
            x, y, btn, duration = self.params
            btn_name = "ЛКМ" if btn == Button.left else "ПКМ"
            pos_str = f"({x},{y})" if x is not None and y is not None else "(текущая позиция)"
            if duration is None:
                return f"Зажать {btn_name} (не отпускать) {pos_str}"
            else:
                return f"Зажать {btn_name} на {duration} мс {pos_str}"
        elif self.action in ("Click Left", "Click Right"):
            x, y = self.params
            btn_name = "ЛКМ" if self.action == "Click Left" else "ПКМ"
            pos_str = f"({x},{y})" if x is not None and y is not None else "(текущая позиция)"
            return f"Клик {btn_name} {pos_str}"
        else:
            return f"{self.action} {self.params}"

def save_macros(macros, path=MACROS_PATH):
    serializable = {}
    for name, steps in macros.items():
        serializable[name] = []
        for s in steps:
            if s.action == "Hold Click":
                btn_str = "left" if s.params[2] == Button.left else "right"
                duration_val = s.params[3] if s.params[3] is not None else ""
                step = {"action": s.action,
                        "params": [
                            s.params[0], 
                            s.params[1], 
                            btn_str, 
                            duration_val]}
            else:
                step = {"action": s.action, "params": s.params}
            serializable[name].append(step)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(serializable, f, ensure_ascii=False, indent=2)

def load_macros(path=MACROS_PATH):
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
        macros = {}
        for name, steps in data.items():
            macro_steps = []
            for s in steps:
                if s["action"] == "Hold Click":
                    from pynput.mouse import Button
                    btn = Button.left if s["params"][2] == "left" else Button.right
                    duration_val = s["params"][3]
                    duration = None if duration_val == "" or duration_val is None else int(duration_val)
                    params = (s["params"][0], s["params"][1], btn, duration)
                else:
                    params = tuple(s["params"]) if isinstance(s["params"], list) else s["params"]
                macro_steps.append(MacroStep(s["action"], params))
            macros[name] = macro_steps
        return macros

def save_hotkey(hotkey, filename=HOTKEY_PATH):
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump({"hotkey": hotkey}, f, ensure_ascii=False)

def load_hotkey(filename=HOTKEY_PATH):
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data.get("hotkey", "<f6>")
    return "<f6>"

class MacroExecutor(threading.Thread):
    def __init__(self, macro_steps):
        super().__init__()
        self.macro_steps = macro_steps
        self.running = threading.Event()
        self.running.set()

    def stop(self):
        self.running.clear()

    def log(self, message):
        print(f"[Макрос] {message}")

    def run(self):
        self.log("Макрос запущен, ожидаем 3 секунды перед стартом...")
        time.sleep(3)
        self.log("Начинаем выполнять макрос")
        try:
            while self.running.is_set():
                for step in self.macro_steps:
                    if not self.running.is_set():
                        self.log("Макрос остановлен")
                        break
                    try:
                        if step.action == "Delay":
                            self.log(f"Задержка {step.params} мс")
                            time.sleep(step.params / 1000)
                        elif step.action == "Hold Click":
                            x, y, btn, duration = step.params
                            if x is not None and y is not None:
                                mouse.position = (x, y)
                            btn_name = "ЛКМ" if btn == Button.left else "ПКМ"
                            if duration is None:
                                self.log(f"Зажимаю {btn_name} (не отпускать до остановки)")
                                mouse.press(btn)
                                # Ждём, пока макрос не будет остановлен, с паузой для процессора
                                while self.running.is_set():
                                    time.sleep(0.05)  # 50 мс пауза — процессор не нагружается
                                self.log(f"Отпускание {btn_name} (макрос остановлен)")
                                mouse.release(btn)  # Отпускаем только когда stop() вызван
                            else:
                                self.log(f"Удержание {btn_name} на {duration} мс")
                                mouse.press(btn)
                                time.sleep(duration / 1000)
                                mouse.release(btn)
                                self.log(f"Отпускание {btn_name}")
                                time.sleep(0.3)
                    except Exception as e:
                        self.log(f"Ошибка в шаге: {e}")
        except Exception as e:
            self.log(f"Ошибка запуска макроса: {e}")

def download_file(url, local_path):
    try:
        with requests.get(url, stream=True, timeout=30) as r:
            r.raise_for_status()
            with open(local_path, 'wb') as f:
                shutil.copyfileobj(r.raw, f)
        return True
    except Exception as e:
        print(f"Ошибка скачивания: {e}")
        return False

def launch_updater(old_exe, new_exe):
    bat_content = f"""@echo off
:waitloop
del "{old_exe}" >nul 2>nul
if exist "{old_exe}" (
  timeout /t 1 >nul
  goto waitloop
)
move /y "{new_exe}" "{old_exe}" >nul
if exist "{new_exe}" (
  echo Не удалось переместить файл. Возможно, недостаточно прав.
  pause
  exit /b 1
)
start "" "{old_exe}"
del "%~f0"
"""
    bat_path = os.path.join(os.path.dirname(old_exe), 'updater.bat')
    with open(bat_path, 'w', encoding='utf-8') as f:
        f.write(bat_content)
    os.startfile(bat_path)
    sys.exit(0)

def check_for_update_and_prompt(parent=None):
    # 1. Проверяем, что программа скомпилирована в exe
    if not getattr(sys, 'frozen', False):
        if parent:
            QMessageBox.information(parent, "Обновление", 
                "Автообновление доступно только в собранном EXE-файле.\n"
                "Скачайте новую версию с GitHub вручную.")
        return

    # 2. Проверяем, можно ли писать в папку программы
    test_file = os.path.join(APP_DIR, "_test_write.tmp")
    try:
        with open(test_file, 'w') as f:
            f.write('test')
        os.remove(test_file)
    except:
        if parent:
            QMessageBox.warning(parent, "Ошибка", 
                "Нет прав на запись в папку программы.\n"
                "Запустите приложение от имени администратора или переместите в другую папку.")
        return

    try:
        resp = requests.get(GITHUB_API_LATEST_RELEASE, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        latest_version = data['tag_name'].lstrip('v')
        
        if latest_version != APP_VERSION:
            assets = data.get('assets', [])
            exe_url = None
            for asset in assets:
                if asset['name'].lower().endswith('.exe'):
                    exe_url = asset['browser_download_url']
                    break
            
            if not exe_url:
                if parent:
                    QMessageBox.warning(parent, "Ошибка обновления",
                        "В последнем релизе на GitHub не найден .exe файл.\n"
                        "Пожалуйста, скачайте обновление вручную.")
                return

            changelog = data.get('body', '')
            msg = f"Доступна новая версия {latest_version}.\n\n{changelog}\n\nСкачать и обновить?"
            reply = QMessageBox.question(parent, "Обновление доступно", msg,
                                          QMessageBox.Yes | QMessageBox.No)
            if reply == QMessageBox.Yes:
                tmp_exe = os.path.join(APP_DIR, "new_version.exe")
                if download_file(exe_url, tmp_exe):
                    launch_updater(sys.executable, tmp_exe)
                else:
                    QMessageBox.critical(parent, "Ошибка",
                        "Не удалось скачать обновление. Проверьте подключение к интернету.")
    except requests.exceptions.RequestException as e:
        print("Проверка обновлений не удалась:", e)
        if parent:
            QMessageBox.information(parent, "Обновление",
                "Не удалось проверить обновления (ошибка сети).")
    except Exception as e:
        print("Неизвестная ошибка при проверке обновлений:", e)

class MacroEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AyroClick")
        self.macros = load_macros()
        self.current_macro_name = None
        self.macro_steps = []
        self.executor = None
        self.bound_hotkey = load_hotkey()

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QListWidget.SingleSelection)

        self.combo_macros = QComboBox()
        self.combo_macros.addItems(sorted(self.macros.keys()))
        self.combo_macros.currentIndexChanged.connect(self.load_selected_macro)

        self.add_click_btn = QPushButton("Добавить клик мыши")
        self.add_hold_btn = QPushButton("Добавить удержание кнопки")
        self.add_delay_btn = QPushButton("Добавить задержку")
        self.delete_btn = QPushButton("Удалить шаг")
        self.save_macro_btn = QPushButton("Сохранить макрос")
        self.delete_macro_btn = QPushButton("Удалить макрос")
        self.bind_hotkey_btn = QPushButton(f"Установить горячую клавишу (Текущая: {self.bound_hotkey})")
        self.run_btn = QPushButton("Запустить макрос")
        self.stop_btn = QPushButton("Остановить макрос")
        self.stop_btn.setEnabled(False)

        self.add_click_btn.clicked.connect(self.add_click)
        self.add_hold_btn.clicked.connect(self.add_hold)
        self.add_delay_btn.clicked.connect(self.add_delay)
        self.delete_btn.clicked.connect(self.delete_step)
        self.save_macro_btn.clicked.connect(self.save_current_macro)
        self.delete_macro_btn.clicked.connect(self.delete_current_macro)
        self.bind_hotkey_btn.clicked.connect(self.bind_hotkey)
        self.run_btn.clicked.connect(self.start_macro)
        self.stop_btn.clicked.connect(self.stop_macro)

        top_layout = QHBoxLayout()
        top_layout.addWidget(QLabel("Выбор макроса:"))
        top_layout.addWidget(self.combo_macros)
        top_layout.addWidget(self.save_macro_btn)
        top_layout.addWidget(self.delete_macro_btn)

        btn_layout = QHBoxLayout()
        btn_layout.addWidget(self.add_click_btn)
        btn_layout.addWidget(self.add_hold_btn)
        btn_layout.addWidget(self.add_delay_btn)
        btn_layout.addWidget(self.delete_btn)

        control_layout = QHBoxLayout()
        control_layout.addWidget(self.bind_hotkey_btn)
        control_layout.addWidget(self.run_btn)
        control_layout.addWidget(self.stop_btn)

        main_layout = QVBoxLayout()
        main_layout.addLayout(top_layout)
        main_layout.addWidget(QLabel("Шаги макроса:"))
        main_layout.addWidget(self.list_widget)
        main_layout.addLayout(btn_layout)
        main_layout.addLayout(control_layout)

        container = QWidget()
        container.setLayout(main_layout)
        self.setCentralWidget(container)

        self.hotkey_listener = None
        self.start_hotkey_listener()

        if self.macros:
            self.load_selected_macro(0)

    def start_hotkey_listener(self):
        if self.hotkey_listener:
            self.hotkey_listener.stop()
        try:
            self.hotkey_listener = keyboard.GlobalHotKeys({
                self.bound_hotkey: self.toggle_macro
            })
            self.hotkey_listener.start()
        except Exception as e:
            QMessageBox.warning(self, "Ошибка",
                                f"Не удалось установить горячую клавишу: {e}")

    def bind_hotkey(self):
        self.bind_hotkey_btn.setText("Нажмите клавишу...")
        self.bind_hotkey_btn.setEnabled(False)
        listener = keyboard.Listener(on_press=self.on_key_press_bind)
        listener.start()

    def on_key_press_bind(self, key):
        try:
            if isinstance(key, keyboard.KeyCode) and key.char:
                key_str = f"<{key.char}>"
            else:
                key_str = f"<{key.name}>"
        except Exception:
            key_str = "<unknown>"
        self.bound_hotkey = key_str
        save_hotkey(self.bound_hotkey)
        self.bind_hotkey_btn.setText(f"Установить горячую клавишу (Текущая: {self.bound_hotkey})")
        self.bind_hotkey_btn.setEnabled(True)
        self.start_hotkey_listener()
        return False

    def load_selected_macro(self, index):
        if index < 0:
            return
        name = self.combo_macros.currentText()
        if name in self.macros:
            self.macro_steps = list(self.macros[name])
            self.update_steps_list()
            self.current_macro_name = name

    def update_steps_list(self):
        self.list_widget.clear()
        for step in self.macro_steps:
            self.list_widget.addItem(str(step))

    def add_click(self):
        x_str, ok_x = QInputDialog.getText(self, "Координата X",
                                           "Введите координату X (оставьте пустым для текущей позиции):")
        if not ok_x:
            return
        y_str, ok_y = QInputDialog.getText(self, "Координата Y",
                                           "Введите координату Y (оставьте пустым для текущей позиции):")
        if not ok_y:
            return
        x = int(x_str) if x_str.isdigit() else None
        y = int(y_str) if y_str.isdigit() else None
        btn_choice, ok_btn = QInputDialog.getItem(self, "Выберите кнопку мыши",
                                                  "Кнопка:", ["ЛКМ", "ПКМ"], 0, False)
        if not ok_btn:
            return
        action = "Click Left" if btn_choice == "ЛКМ" else "Click Right"
        step = MacroStep(action, (x, y))
        self.macro_steps.append(step)
        self.update_steps_list()

    def add_hold(self):
        x_str, ok_x = QInputDialog.getText(self, "Координата X",
                                           "Введите координату X (оставьте пустым для текущей позиции):")
        if not ok_x:
            return
        y_str, ok_y = QInputDialog.getText(self, "Координата Y",
                                           "Введите координату Y (оставьте пустым для текущей позиции):")
        if not ok_y:
            return
        x = int(x_str) if x_str.isdigit() else None
        y = int(y_str) if y_str.isdigit() else None
        btn_choice, ok_btn = QInputDialog.getItem(self, "Выберите кнопку мыши",
                                                  "Кнопка:", ["ЛКМ", "ПКМ"], 0, False)
        if not ok_btn:
            return
        
        # Запрашиваем время удержания, но позволяем оставить пустым
        time_input, ok_dur = QInputDialog.getText(self, "Время удержания", 
                                                  "Введите время удержания (мс), или оставьте пустым для неопределённого удержания:")
        if not ok_dur:
            return
        
        duration = None
        if time_input.strip() != "":
            try:
                duration = int(time_input)
            except ValueError:
                QMessageBox.warning(self, "Ошибка", "Некорректное значение времени. Используйте целое число или оставьте пустым.")
                return
        
        btn = Button.left if btn_choice == "ЛКМ" else Button.right
        step = MacroStep("Hold Click", (x, y, btn, duration))
        self.macro_steps.append(step)
        self.update_steps_list()

    def add_delay(self):
        delay, ok = QInputDialog.getInt(self, "Добавить задержку", "Введите задержку в миллисекундах:", min=0)
        if ok:
            step = MacroStep("Delay", delay)
            self.macro_steps.append(step)
            self.update_steps_list()

    def delete_step(self):
        selected = self.list_widget.currentRow()
        if selected >= 0:
            self.macro_steps.pop(selected)
            self.update_steps_list()

    def save_current_macro(self):
        name, ok = QInputDialog.getText(self, "Имя макроса", "Введите имя макроса:")
        if ok and name:
            self.macros[name] = list(self.macro_steps)
            save_macros(self.macros)
            if name not in [self.combo_macros.itemText(i) for i in range(self.combo_macros.count())]:
                self.combo_macros.addItem(name)
            idx = self.combo_macros.findText(name)
            self.combo_macros.setCurrentIndex(idx)
            self.current_macro_name = name
            QMessageBox.information(self, "Сохранено", f"Макрос '{name}' сохранён.")

    def delete_current_macro(self):
        name = self.combo_macros.currentText()
        if name in self.macros:
            reply = QMessageBox.question(self, "Удалить макрос",
                                         f"Удалить макрос '{name}'?",
                                         QMessageBox.Yes | QMessageBox.No)
            if reply == QMessageBox.Yes:
                del self.macros[name]
                save_macros(self.macros)
                self.combo_macros.removeItem(self.combo_macros.currentIndex())
                self.macro_steps = []
                self.update_steps_list()
                self.current_macro_name = None

    def start_macro(self):
        if self.executor and self.executor.is_alive():
            QMessageBox.warning(self, "Внимание", "Макрос уже запущен!")
            return
        if not self.macro_steps:
            QMessageBox.warning(self, "Внимание", "Макрос пустой!")
            return
        self.executor = MacroExecutor(self.macro_steps)
        self.executor.start()
        self.run_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)

    def stop_macro(self):
        if self.executor:
            self.executor.stop()
            self.executor.join()
        self.run_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)

    def toggle_macro(self):
        if self.executor and self.executor.is_alive():
            self.stop_macro()
            print("[Горячая клавиша] Макрос остановлен.")
        else:
            self.start_macro()
            print("[Горячая клавиша] Макрос запущен.")

    def closeEvent(self, event):
        self.stop_macro()
        if self.hotkey_listener:
            self.hotkey_listener.stop()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    check_for_update_and_prompt()
    window = MacroEditor()
    window.resize(900, 550)
    window.show()
    sys.exit(app.exec_())
