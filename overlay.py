import sys
from PyQt6.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QColor

class SubtitleOverlay(QWidget):
    def __init__(self):
        super().__init__()
        self.initUI()
        
    def initUI(self):
        # Frameless, always on top, tool window
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | 
                            Qt.WindowType.WindowStaysOnTopHint | 
                            Qt.WindowType.Tool)
        
        # Semi-transparent background
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background-color: rgba(0, 0, 0, 180); border-radius: 10px;")
        
        self.layout = QVBoxLayout()
        self.layout.setContentsMargins(10, 10, 10, 10)
        
        self.label = QLabel("等待游戏窗口...")
        self.label.setStyleSheet("color: red; font-weight: bold; background-color: transparent;")
        
        font = QFont("Microsoft YaHei", 14)
        self.label.setFont(font)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setWordWrap(True)
        
        self.layout.addWidget(self.label)
        self.setLayout(self.layout)
        
        self.resize(800, 80)
        
    def update_text(self, text: str):
        self.label.setText(text)
        
    def update_position(self, game_rect: dict):
        if not game_rect:
            return
            
        x = game_rect['left']
        w = game_rect['width']
        h = 100 # Subtitle bar height
        # Position at the bottom INSIDE the game window
        y = game_rect['top'] + game_rect['height'] - h
        
        # Position right below the game window
        self.setGeometry(x, y, w, h)
        
        if not self.isVisible():
            self.show()
