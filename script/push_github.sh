#!/usr/bin/env bash
# ============================================================================
# push_github.sh - Bu depoyu GitHub'a gonder (ilk push + sonraki push'lar)
# ============================================================================
# Kullanim:
#   ./script/push_github.sh                 # mevcut remote'a push (HTTPS/SSH)
#   ./script/push_github.sh --ssh           # SSH remote kullan
#   ./script/push_github.sh --token <TOKEN> # HTTPS + Personal Access Token
#   ./script/push_github.sh --help
#
# ONCE YAPILMASI GEREKENLER (bir kez):
#   1) GitHub'da bos depo olustur:  https://github.com/new
#        Owner: Open-Change   Repository name: liteec-5a75e
#        Public/Private: size karar verin   "Add a README" ISARETLEMEYIN
#   2) Kimlik dogrulama (birini secin):
#      a) SSH:  ssh-keygen -t ed25519 -C "eposta" -f ~/.ssh/id_ed25519
#               cat ~/.ssh/id_ed25519.pub
#               -> https://github.com/settings/keys  (New SSH key -> yapistir)
#      b) Token: https://github.com/settings/tokens  (classic, 'repo' yetkisi)
#               ./script/push_github.sh --token ghp_xxxxxxxx
#
# Sonra: ./script/push_github.sh
# ============================================================================
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KULLANICI="Open-Change"
DEPO="liteec-5a75e"
MOD="https"
TOKEN=""

while [ $# -gt 0 ]; do
    case "$1" in
        --ssh)   MOD="ssh"; shift ;;
        --token) TOKEN="${2:-}"; MOD="token"; shift 2 ;;
        -h|--help) sed -n '2,26p' "$0"; exit 0 ;;
        *) echo "Bilinmeyen arguman: $1"; exit 1 ;;
    esac
done

cd "$ROOT" || exit 1

echo "============================================================"
echo " GitHub'a gonder: $KULLANICI/$DEPO"
echo "============================================================"
echo "  Dizin : $ROOT"
echo "  Mod   : $MOD"
echo "============================================================"

# ---------------------------------------------------------------- on kontroller
if [ ! -d .git ]; then
    echo "HATA: .git yok. Once 'git init -b main' yapin."
    exit 1
fi

if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
    echo "HATA: hic commit yok. Once 'git add -A && git commit' yapin."
    exit 1
fi

echo ""
echo ">>> Yerel durum"
git log --oneline -1
echo "  dosya: $(git ls-files | wc -l)"
echo "  branch: $(git rev-parse --abbrev-ref HEAD)"

# ---------------------------------------------------------------- remote ayarla
case "$MOD" in
    ssh)
        URL="git@github.com:$KULLANICI/$DEPO.git"
        ;;
    token)
        if [ -z "$TOKEN" ]; then
            echo "HATA: --token ile token verilmedi."
            exit 1
        fi
        URL="https://$KULLANICI:$TOKEN@github.com/$KULLANICI/$DEPO.git"
        ;;
    *)
        URL="https://github.com/$KULLANICI/$DEPO.git"
        ;;
esac

if git remote get-url origin >/dev/null 2>&1; then
    git remote set-url origin "$URL"
else
    git remote add origin "$URL"
fi
echo ""
echo ">>> remote origin: $(git remote get-url origin | sed 's/:[^@]*@/:***@/')"

# ---------------------------------------------------------------- push
echo ""
echo ">>> push deneniyor..."
if [ "$MOD" = "token" ]; then
    git push -u origin main 2>&1 | tail -12
else
    GIT_TERMINAL_PROMPT=0 git push -u origin main 2>&1 | tail -12
fi
RC=${PIPESTATUS[0]}

echo ""
if [ "$RC" -eq 0 ]; then
    echo "============================================================"
    echo " BASARILI: depo GitHub'a gonderildi"
    echo "============================================================"
    echo "  https://github.com/$KULLANICI/$DEPO"
else
    echo "============================================================"
    echo " PUSH BASARISIZ (rc=$RC)"
    echo "============================================================"
    echo ""
    echo "Olasi nedenler ve cozumler:"
    echo ""
    echo "  1) 'Repository not found'"
    echo "     -> Depo GitHub'da HENUZ YOK. Olusturun:"
    echo "        https://github.com/new"
    echo "        Owner: $KULLANICI   Name: $DEPO"
    echo "        'Add a README' ISARETLEMEYIN (bos depo olmali)"
    echo ""
    echo "  2) 'Permission denied (publickey)'  (SSH modu)"
    echo "     -> SSH anahtari GitHub hesabina eklenmemis:"
    echo "        cat ~/.ssh/id_ed25519.pub"
    echo "        https://github.com/settings/keys  -> New SSH key"
    echo ""
    echo "  3) 'Authentication failed' / 'could not read Username'  (HTTPS)"
    echo "     -> Personal Access Token gerekli:"
    echo "        https://github.com/settings/tokens  (classic, 'repo' yetkisi)"
    echo "        ./script/push_github.sh --token ghp_xxxxxxxx"
    echo ""
    echo "  4) 'Updates were rejected'"
    echo "     -> Uzak depoda commit var. Once cekin:"
    echo "        git pull --rebase origin main"
fi
exit $RC
