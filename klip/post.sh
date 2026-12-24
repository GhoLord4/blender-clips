set -euo pipefail

gonder() {
  local kod
  kod=$(curl -sS -o yanit.txt -w '%{http_code}' "$@" "$KANCA?wait=true")
  echo "discord: $kod"
  if [ "${kod:0:1}" != "2" ]; then
    head -c 300 yanit.txt
    return 1
  fi
}

boyut() { stat -c %s "$1"; }

rapor_yap() {
  rm -rf rapor rapor.zip
  mkdir -p rapor
  echo "https://github.com/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}" > rapor/calisma.txt
  for f in derleme.txt cek.txt kur.txt test.txt eksik.txt out/cek_rapor.txt render/klip_*.txt kareler/*.txt onceki/*.txt; do
    if [ -f "$f" ]; then cp "$f" rapor/; fi
  done
  for k in out/tani onceki/tani; do
    if [ -d "$k" ]; then cp -r "$k" rapor/; fi
  done
  (cd rapor && zip -q -r ../rapor.zip .)
  if [ "$(boyut rapor.zip)" -gt 9000000 ]; then
    rm -rf rapor/tani rapor.zip
    (cd rapor && zip -q -r ../rapor.zip .)
  fi
}

ses_hazirla() {
  python3 klip/ses.py efekt.wav
  if [ -n "${MUZIK_URL:-}" ] && curl -fsSL -o muzik "$MUZIK_URL"; then
    ffmpeg -v error -y -ss "${MUZIK_SANIYE:-0}" -t 30 -i muzik -i efekt.wav -filter_complex "[0:a]aresample=48000,apad=whole_dur=30[m];[1:a]volume=0.5[e];[m][e]amix=inputs=2:normalize=0,alimiter=limit=0.95,afade=t=out:st=29.5:d=0.5[s]" -map "[s]" -t 30 ses.wav
  else
    cp efekt.wav ses.wav
  fi
}

case "$1" in
  test)
    ses_hazirla
    python3 klip/efekt.py 'kareler/t_*.jpg' hazir onceki/etiket.png
    python3 klip/efekt.py 'kareler/o_*.jpg' on onceki/etiket.png
    ffmpeg -v error -y -pattern_type glob -i 'hazir/*.jpg' -vf "scale=360:640:flags=lanczos,tile=8x4:padding=4" -frames:v 1 -q:v 3 kareler.jpg
    adet=$(find on -name 'o_*.jpg' | wc -l)
    echo "önizleme karesi: $adet/900"
    for hiz in 23 26 29; do
      ffmpeg -v error -y -framerate 30 -pattern_type glob -i 'on/o_*.jpg' -i ses.wav -shortest -vf format=yuv420p -c:v libx264 -preset slow -crf "$hiz" -c:a aac -b:a 128k -movflags +faststart onizleme.mp4
      [ "$(boyut onizleme.mp4)" -gt 9300000 ] || break
    done
    cat kareler/*.txt 2>/dev/null | awk '/SURE/ {t+=$NF; n++} END {if (n) printf "ortalama %.1f sn/kare • tam video tahmini %.0f dk (%s makine)\n", t/n, t/n*1800/ENVIRON["MAKINE"]/60, ENVIRON["MAKINE"]}' | tee test.txt
    ;;
  at_test)
    ozet=$(cat onceki/*.txt test.txt | grep -h "sürüm\|gövde:\|seçilen bölge\|yol: \|DİKKAT\|ortalama\|yazı tipi\|en yüksek RAM" | sed 's/^\[[^]]*\] //' | sort -u | head -c 1500)
    gonder --form-string "content=**${BASLIK}**
${ozet}" -F "a=@onizleme.mp4"
    gonder -F "a=@kareler.jpg"
    rapor_yap
    gonder -F "a=@rapor.zip"
    ;;
  tam)
    adet=$(find kareler -name 'k_*.jpg' 2>/dev/null | wc -l)
    echo "kare: $adet"
    [ "$adet" -eq 1800 ] || { echo "eksik kare var: $adet/1800" | tee eksik.txt; exit 1; }
    ses_hazirla
    ffmpeg -v error -nostats -y -framerate 60 -start_number 1 -i kareler/k_%04d.jpg -i ses.wav -shortest \
      -vf "scale=2160:3840:flags=lanczos,unsharp=5:5:0.35,format=yuv420p10le" -c:a aac -b:a 256k \
      -c:v libx265 -preset medium -crf 20 -x265-params log-level=error -tag:v hvc1 -movflags +faststart klip_4k60.mp4
    hiz=2250
    for gecis in 1 2; do
      if [ "$gecis" = 1 ]; then son=(-an -f null /dev/null); else son=(-map 0:a -c:a aac -b:a 128k -movflags +faststart klip_1080p60.mp4); fi
      ffmpeg -v error -y -i klip_4k60.mp4 -map 0:v -vf "scale=1080:1920:flags=lanczos,format=yuv420p" -c:v libx264 -preset slow -b:v ${hiz}k -maxrate 4500k -bufsize 6000k -pass "$gecis" "${son[@]}"
    done
    ls -la klip_*.mp4
    ;;
  at_tam)
    etiket="klip-$(date +%Y%m%d-%H%M)"
    gh release create "$etiket" klip_4k60.mp4 --title "$BASLIK" --notes "#EpicPartner"
    adres="https://github.com/${GITHUB_REPOSITORY}/releases/download/${etiket}/klip_4k60.mp4"
    mb=$(( $(boyut klip_4k60.mp4) / 1048576 ))
    gonder --form-string "content=**${BASLIK}**
4K 60 FPS (${mb} MB): ${adres}" -F "a=@klip_1080p60.mp4"
    rapor_yap
    gonder -F "a=@rapor.zip"
    ;;
  at_resim)
    ek=()
    no=0
    for f in render/resim_*.jpg; do no=$((no + 1)); ek+=(-F "f$no=@$f"); done
    gonder --form-string "content=**${BASLIK}**" "${ek[@]}"
    rapor_yap
    gonder -F "a=@rapor.zip"
    ;;
  at_profil)
    ek=()
    no=0
    for f in render/banner_680x240.png render/pfp_1024x1024.png render/banner_buyuk.jpg; do
      if [ -f "$f" ]; then no=$((no + 1)); ek+=(-F "f$no=@$f"); fi
    done
    gonder --form-string "content=**${BASLIK}**" "${ek[@]}"
    rapor_yap
    gonder -F "a=@rapor.zip"
    ;;
  hata)
    rapor_yap
    gonder --form-string "content=**Klip hata verdi**
https://github.com/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}" -F "a=@rapor.zip" || true
    ;;
  sakla)
    rapor_yap
    python3 klip/efekt.py etiket out/yazi.ttf rapor/etiket.png || true
    ;;
esac
