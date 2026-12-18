"""HAY Light Studio: green rail, quiet canvas and white editor cards."""
STUDIO_STYLE = """
QWidget {background:transparent;color:#243C36;font-family:'Inter','SF Pro Display','Segoe UI','DejaVu Sans',Arial;font-size:12px;}
QMainWindow {background:#E4EEE8;}
QWidget#studioRoot {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #8ACC62,stop:0.45 #5FAE70,stop:1 #276A65);}
QFrame#workspaceSurface {background:#F4F5F8;border:1px solid #DDE5E1;border-radius:23px;}
QFrame#sideBar {background:transparent;border:0;}
QLabel#sideLogo {font-size:27px;font-weight:800;color:#123D31;letter-spacing:2px;}
QLabel#sideTitle {font-size:12px;font-weight:600;color:#1C4B39;}
QFrame#sideBar QLabel#overline {font-size:10px;color:#214F3B;letter-spacing:1px;}
QFrame#sideBar QLabel#muted,QFrame#sideBar QLabel#helper {color:#214F3B;font-size:10px;}
QLabel#brand {font-size:23px;font-weight:750;color:#203A32;}
QLabel#pageTitle {font-size:22px;font-weight:750;color:#203A32;}
QLabel#panelTitle {font-size:14px;font-weight:700;color:#26483D;}
QLabel#overline,QLabel#section {font-size:10px;font-weight:700;color:#63796F;letter-spacing:.7px;}
QLabel#fieldLabel {font-size:11px;font-weight:600;color:#4C665A;}
QLabel#helper,QLabel#subtle,QLabel#muted {color:#6C7F77;font-size:11px;}
QLabel#chip {background:#EDF6EF;color:#37644D;border:1px solid #DAEADD;border-radius:10px;padding:5px 8px;font-size:10px;}
QFrame#surfacePanel,QFrame#card,QGroupBox {background:#FFFFFF;border:1px solid #E6EBE8;border-radius:16px;}
QGroupBox {margin-top:12px;padding:15px 12px 12px;font-weight:600;}
QGroupBox::title {subcontrol-origin:margin;left:12px;padding:0 6px;color:#38644E;background:#F4F5F8;}
QFrame#hairline {border:0;border-top:1px solid #DFE8E1;min-height:1px;max-height:1px;}
QFrame#sideBar QFrame#hairline {border-top:1px solid rgba(27,78,49,38);}
QFrame#stepRail {background:#EAEFEB;border:0;border-radius:12px;}
QPushButton {background:#FFFFFF;color:#39574A;border:1px solid #DEE7E1;border-radius:9px;padding:8px 11px;font-weight:600;min-height:15px;}
QPushButton:hover {background:#F0F7F1;border-color:#9DC4A6;}
QPushButton:pressed {background:#DFEEE2;border-color:#6A9F7A;}
QPushButton:focus {border-color:#488B69;}
QPushButton:disabled {background:#F0F3F1;color:#9CAAA2;border-color:#E4EAE6;}
QPushButton#primary {background:#245C4F;color:#FFFFFF;border:1px solid #245C4F;padding:9px 14px;}
QPushButton#primary:hover {background:#317360;border-color:#317360;}
QPushButton#primary:pressed {background:#194A3D;}
QPushButton#primary:disabled {background:#DDE8E1;color:#8DA396;border-color:#DDE8E1;}
QPushButton#danger {color:#B65858;}
QPushButton#step {background:transparent;border:1px solid transparent;color:#75857A;border-radius:9px;padding:7px 8px;font-size:11px;}
QPushButton#step:hover {background:#F6FAF6;color:#3C6450;}
QPushButton#stepSelected {background:#FFFFFF;border:1px solid #DCE8DF;color:#28563E;border-radius:9px;padding:7px 8px;font-size:11px;}
QPushButton#modeAction {text-align:left;background:transparent;border:1px solid transparent;border-radius:12px;color:#184832;padding:11px;font-weight:600;}
QPushButton#modeAction:hover {background:rgba(255,255,255,80);}
QPushButton#modeSelected {text-align:left;background:#FFFFFF;border:1px solid #E6F0E4;border-radius:12px;color:#245640;padding:11px;font-weight:700;}
QPushButton#modeSelected:hover {background:#F4FBF1;}
QPushButton#sidebarTool {text-align:left;background:transparent;border:1px solid transparent;border-radius:8px;color:#16452F;padding:5px 9px;font-size:11px;font-weight:500;}
QPushButton#sidebarTool:hover {background:rgba(255,255,255,90);color:#123A2C;}
QPushButton#recentProject {text-align:left;background:rgba(255,255,255,48);border:1px solid transparent;border-radius:8px;color:#1D4C37;padding:6px 8px;font-size:11px;}
QPushButton#recentProject:hover {background:rgba(255,255,255,120);border-color:rgba(255,255,255,150);}
QPushButton#smallAction {background:#FFFFFF;border:1px solid #DDE7DF;color:#416653;border-radius:9px;padding:8px 11px;}
QFrame#sideBar QPushButton#smallAction {background:rgba(255,255,255,120);border:1px solid rgba(255,255,255,90);color:#174733;font-size:10px;padding:7px;}
QFrame#toolStrip {background:#EBF0EC;border:0;border-radius:10px;}
QPushButton#toolAction {background:transparent;border:0;border-radius:7px;color:#597263;padding:6px 7px;font-size:10px;}
QPushButton#toolAction:hover {background:#FFFFFF;color:#2A5F45;}
QPushButton#play {background:#245C4F;color:#FFFFFF;border:0;border-radius:10px;padding:7px;}
QLabel#videoSurface {background:#101715;color:#ADBEB4;border:1px solid #263E32;border-radius:12px;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QFontComboBox {background:#F8FAF8;color:#304D3D;border:1px solid #DFE8E1;border-radius:8px;padding:7px 9px;selection-background-color:#CDE5D2;selection-color:#234C37;}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus {border-color:#689A79;background:#FFFFFF;}
QComboBox::drop-down {border:0;width:22px;}
QComboBox QAbstractItemView {background:#FFFFFF;border:1px solid #DCE7DF;color:#304D3D;selection-background-color:#E3F0E5;selection-color:#28573D;}
QListWidget {background:#FFFFFF;border:1px solid #E0E8E2;border-radius:10px;padding:5px;outline:0;}
QListWidget::item {padding:8px;margin:2px 0;border-radius:6px;}
QListWidget::item:selected {background:#E0EFE3;color:#27583D;}
QTabWidget::pane {background:#FFFFFF;border:0;}
QTabBar::tab {background:transparent;color:#829087;border:0;border-bottom:2px solid transparent;padding:10px 7px;font-size:11px;}
QTabBar::tab:selected {color:#285D44;font-weight:700;border-bottom:2px solid #4B9561;}
QTabBar::tab:hover {background:#F2F7F2;color:#285D44;}
QCheckBox {spacing:8px;color:#355342;}
QCheckBox::indicator {width:16px;height:16px;}
QProgressBar {background:#EAF0EB;border:0;border-radius:5px;text-align:center;height:9px;color:#2C6746;}
QProgressBar::chunk {background:#6EB27B;border-radius:5px;}
QTableWidget {background:#FFFFFF;alternate-background-color:#F7FAF7;border:0;border-radius:8px;gridline-color:#EDF2EE;selection-background-color:#E2F0E4;selection-color:#27583C;font-size:12px;}
QTableWidget::item {padding:6px;}
QHeaderView::section {background:#F0F5F1;color:#6A7D70;border:0;border-bottom:1px solid #E4EBE5;padding:9px;font-size:10px;font-weight:600;}
QSlider::groove:horizontal {height:4px;background:#DFE9E2;border-radius:2px;}
QSlider::handle:horizontal {width:13px;margin:-5px 0;border-radius:6px;background:#458366;}
QScrollArea {border:0;background:transparent;}
QScrollBar:vertical {background:transparent;width:7px;border:0;margin:2px;}
QScrollBar::handle:vertical {background:#D2DED4;border-radius:3px;min-height:28px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar:horizontal {background:transparent;height:7px;border:0;}
QScrollBar::handle:horizontal {background:#D2DED4;border-radius:3px;min-width:28px;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
QTextEdit {background:#FFFFFF;color:#355341;border:1px solid #DFE8E1;border-radius:10px;font-family:'SF Mono','Consolas','DejaVu Sans Mono';font-size:11px;}
QMessageBox,QDialog {background:#F4F7F3;}
QSplitter::handle {background:transparent;width:10px;height:10px;}
QSplitter::handle:hover {background:#DAE7DD;}
QToolTip {background:#285744;color:white;border:0;padding:5px 8px;}
"""
