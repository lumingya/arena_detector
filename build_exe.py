import subprocess
import sys
import os

def install_and_build():
    print("=== [1/3] 正在检查并自动配置 Python 开发环境 ===")
    required_packages = ["pywebview", "pyinstaller", "DrissionPage", "pystray", "Pillow"]
    
    for package in required_packages:
        print(f"正在安装/更新依赖：{package}...")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", package])
        except Exception as e:
            print(f"安装 {package} 失败: {str(e)}")
            sys.exit(1)
            
    print("\n=== [2/3] 开始编译并打包桌面应用 ===")
    
    current_dir = os.path.dirname(os.path.abspath(__file__))
    app_script = os.path.join(current_dir, "arena_app.py")
    desktop_dir = "C:/Users/QIU/Desktop"
    
    pyinstaller_cmd = [
        "pyinstaller",
        "--onefile",
        "--noconsole",
        "--name=arena_detector",
        "--hidden-import=pystray._win32",
        "--hidden-import=PIL.Image",
        "--hidden-import=PIL.ImageDraw",
        f"--distpath={desktop_dir}",
        f"--workpath={os.path.join(current_dir, 'build')}",
        f"--specpath={current_dir}",
        app_script
    ]
    
    print("执行打包命令:", " ".join(pyinstaller_cmd))
    
    try:
        subprocess.check_call(pyinstaller_cmd)
        print("\n=== [3/3] 打包完成！ ===")
        print(f"可执行文件已成功生成至桌面：{os.path.join(desktop_dir, 'arena_detector.exe')}")
    except Exception as e:
        print(f"打包过程中遇到错误: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    install_and_build()
