#!/bin/bash
# Script de démarrage pour le serveur MCP Redmine

echo "🚀 Démarrage du serveur MCP Redmine..."

# Aller dans le bon répertoire
cd "$(dirname "$0")"

# Vérifier le fichier .env
if [ ! -f ".env" ]; then
    echo "⚠️ Fichier .env non trouvé. Copiez .env.example vers .env et configurez vos paramètres."
    exit 1
fi

# Vérifier si l'environnement virtuel existe
if [ ! -d "venv" ]; then
    echo "📦 Création de l'environnement virtuel..."
    python3 -m venv venv

    echo "📥 Installation des dépendances..."
    source venv/bin/activate
    pip install -r requirements.txt
else
    source venv/bin/activate
fi

# Lancer le serveur
echo "✅ Configuration trouvée"
echo "🌐 Lancement du serveur MCP..."

exec python3 -m src.main