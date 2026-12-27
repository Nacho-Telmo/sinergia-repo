#!/bin/bash
# ==============================================================================
# Script de automatización total para sinergia-repo
# Huella GPG: 33986859CBA9A0329EE9321E1AA165CC95EBE1F1
# Destino binarios: docs/x86_64/
# Destino web pública: docs/
# ==============================================================================

set -euo pipefail
shopt -s nullglob

REPO_DIR="/home/nacho/sinergia-repo"
DOCS_DIR="$REPO_DIR/docs/x86_64"
KEY_ID="33986859CBA9A0329EE9321E1AA165CC95EBE1F1"

echo "=================================================="
echo " 🚀 Automatizador de Repositorio y Web - Sinergia"
echo "=================================================="

mkdir -p "$DOCS_DIR"

if [ "$#" -gt 0 ]; then
    TARGETS=("$@")
else
    echo "--> No se especificaron paquetes. Procesando todos los PKGBUILDs..."
    mapfile -t TARGETS < <(find "$REPO_DIR/PKGBUILDs" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort)
fi

for pkg in "${TARGETS[@]}"; do
    PKG_PATH="$REPO_DIR/PKGBUILDs/$pkg"
    if [ ! -d "$PKG_PATH" ]; then
        echo "⚠  El directorio PKGBUILDs/$pkg no existe. Se omite."
        continue
    fi

    echo ""
    echo "--------------------------------------------------"
    echo "📦 Compilando y firmando: $pkg"
    echo "--------------------------------------------------"
    cd "$PKG_PATH"

    makepkg -cf --sign --key "$KEY_ID"

    pkgs=(./"${pkg}"-*.pkg.tar.zst)
    if [ "${#pkgs[@]}" -eq 0 ]; then
        echo "❌ ERROR: No se generó binario para $pkg" >&2
        exit 1
    fi

    rm -f "$DOCS_DIR/${pkg}"-*.pkg.tar.zst "$DOCS_DIR/${pkg}"-*.pkg.tar.zst.sig
    mv -f "${pkg}"-*.pkg.tar.zst "${pkg}"-*.pkg.tar.zst.sig "$DOCS_DIR/" 2>/dev/null || mv -f "${pkg}"-*.pkg.tar.zst "$DOCS_DIR/"
done

echo ""
echo "--------------------------------------------------"
echo "⚙  Actualizando base de datos pacman en docs/x86_64..."
echo "--------------------------------------------------"
cd "$DOCS_DIR"

pkg_files=(./*.pkg.tar.zst)
if [ "${#pkg_files[@]}" -eq 0 ]; then
    echo "❌ ERROR CRÍTICO: No se encontraron paquetes *.pkg.tar.zst en $DOCS_DIR" >&2
    exit 1
fi

TMP_DB_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DB_DIR"' EXIT

repo-add -n -s --key "$KEY_ID" "$TMP_DB_DIR/sinergia-repo.db.tar.gz" "${pkg_files[@]}"

for pkg_file in "${pkg_files[@]}"; do
    real_size=$(stat -c "%s" "$pkg_file")
    base_name=$(basename "$pkg_file")
    pkg_id=$(echo "$base_name" | sed -E 's/^([^-]+(-[^-]+)*)-[^-]+\.pkg\.tar\.zst$/\1/')
    db_csize=$(tar -xOzf "$TMP_DB_DIR/sinergia-repo.db.tar.gz" "${pkg_id}/desc" 2>/dev/null | awk '/^%CSIZE%$/{getline; print $0}')
    if [ -z "$db_csize" ] || [ "$real_size" -ne "$db_csize" ]; then
        echo "❌ ERROR CRÍTICO: Desfase de tamaño en $base_name (real=$real_size vs %CSIZE%=${db_csize:-ninguno})" >&2
        exit 1
    fi
done

rm -f sinergia-repo.db* sinergia-repo.files* sinergia.db* sinergia.files*
mv "$TMP_DB_DIR"/sinergia-repo.db.tar.gz* "$TMP_DB_DIR"/sinergia-repo.files.tar.gz* .
ln -sf sinergia-repo.db.tar.gz sinergia-repo.db
ln -sf sinergia-repo.files.tar.gz sinergia-repo.files
ln -sf sinergia-repo.db.tar.gz.sig sinergia-repo.db.sig
[ -f sinergia-repo.files.tar.gz.sig ] && ln -sf sinergia-repo.files.tar.gz.sig sinergia-repo.files.sig

echo "✅ Base de datos re-generada, firmada y verificada al byte (%CSIZE% OK)."

echo ""
echo "--------------------------------------------------"
echo "🌐 Actualizando catálogo web en docs/..."
echo "--------------------------------------------------"
cd "$REPO_DIR"

if [ -f "public/generate.py" ]; then
    python3 public/generate.py
elif [ -f "public/build.sh" ]; then
    bash public/build.sh
elif [ -d "public" ]; then
    rsync -av --exclude='x86_64' public/ docs/
fi

echo "✅ Sitio web y catálogo de aplicaciones sincronizados."

echo ""
read -r -p "¿Deseás hacer git add, commit y push a GitHub ahora mismo? (s/N): " CONFIRM
if [[ "$CONFIRM" =~ ^[Ss]$ ]]; then
    cd "$REPO_DIR"
    git add docs/ PKGBUILDs/
    read -r -p "Mensaje del commit (Enter para valor por defecto): " MSG
    MSG="${MSG:-chore(repo): actualizar paquetes binarios, base de datos limpia y catálogo web}"
    if git diff --cached --quiet; then
        echo "ℹ No hay cambios preparados para commit."
    else
        git commit -m "$MSG"
        git push origin main
        echo ""
        echo "🚀 ¡Todo publicado correctamente en GitHub Pages!"
    fi
fi
