import ctypes
k=ctypes.windll.kernel32
u=ctypes.windll.user32
h=k.GetConsoleWindow()
print('GetConsoleWindow', h, 'visible', bool(u.IsWindowVisible(h)) if h else None)
