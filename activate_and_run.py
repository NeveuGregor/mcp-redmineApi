#!/usr/bin/env python3
"""
Script de lancement du serveur MCP Redmine avec environnement virtuel
Utilisé par Claude Desktop/CLI lorsque l'environnement virtuel est requis
"""

import os
import sys
import subprocess
from pathlib import Path

def main():
    # Chemin vers ce script
    script_dir = Path(__file__).parent
    venv_python = script_dir / "venv" / "bin" / "python3"
    
    # Vérifier que l'environnement virtuel existe
    if not venv_python.exists():
        print("❌ Environnement virtuel non trouvé. Créez-le avec:", file=sys.stderr)
        print("   python3 -m venv venv", file=sys.stderr)
        print("   source venv/bin/activate", file=sys.stderr)
        print("   pip install -r requirements.txt", file=sys.stderr)
        sys.exit(1)
    
    # Lancer le serveur MCP avec l'environnement virtuel
    os.chdir(script_dir)
    os.execv(str(venv_python), [str(venv_python), "-m", "src.main"])

if __name__ == "__main__":
    main()