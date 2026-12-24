set -euo pipefail

SUZGEC="format=gbrp,split=2[a][b];[b]scale=iw/4:ih/4:flags=area,curves=all='0/0 0.70/0 0.90/0.55 1/1',gblur=sigma=7,scale=1080:1920:flags=bicubic,format=gbrp[p];[a][p]blend=all_mode=screen:all_opacity=0.42,eq=saturation=1.10:contrast=1.04,unsharp=5:5:0.45,vignette=angle=PI/7"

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
  if [ -f kareler.jpg ]; then cp kareler.jpg rapor/; fi
  (cd rapor && zip -q -r ../rapor.zip .)
  if [ "$(boyut rapor.zip)" -gt 9000000 ]; then
    rm -rf rapor/tani rapor.zip
    (cd rapor && zip -q -r ../rapor.zip .)
  fi
}

case "$1" in
  test)
    mkdir -p hazir
    for f in render/kare/*.jpg; do
      ffmpeg -v error -y -i "$f" -filter_complex "$SUZGEC" -q:v 2 "hazir/$(basename "$f")"
    done
    ffmpeg -v error -y -pattern_type glob -i 'hazir/*.jpg' -vf "scale=540:960:flags=lanczos,tile=6x2:padding=6" -frames:v 1 -q:v 3 kareler.jpg
    if ls render/on/*.jpg > /dev/null 2>&1; then
      ffmpeg -v error -y -framerate 15 -pattern_type glob -i 'render/on/*.jpg' -vf "scale=540:960:flags=lanczos,format=yuv420p" -c:v libx264 -preset slow -crf 23 -movflags +faststart onizleme.mp4
    fi
    ;;
  at_test)
    cat out/cek_rapor.txt render/klip_kur.txt render/klip_test.txt > rapor.txt
    ozet=$(grep -h "sürüm\|gövde:\|seçilen bölge\|bölge içeriği\|DİKKAT\|ortalama\|teker yerleri\|teker kemiği\|yazı tipi\|en yüksek RAM" rapor.txt | sed 's/^\[[^]]*\] //' | head -c 1500)
    ek=(-F "a=@kareler.jpg")
    [ -f onizleme.mp4 ] && [ "$(boyut onizleme.mp4)" -lt 7000000 ] && ek+=(-F "b=@onizleme.mp4")
    gonder --form-string "content=**${BASLIK}**
${ozet}" "${ek[@]}"
    for f in hazir/*_yan_takip.jpg hazir/*_kod.jpg hazir/*_jant_agir.jpg; do gonder -F "a=@$f"; done
    rapor_yap
    gonder -F "a=@rapor.zip"
    ;;
  tam)
    adet=$(find kareler -name 'k_*.jpg' 2>/dev/null | wc -l)
    echo "kare: $adet"
    [ "$adet" -eq 1800 ] || { echo "eksik kare var: $adet/1800" | tee eksik.txt; exit 1; }
    ses=()
    sesc=(-an)
    if [ -n "${MUZIK_URL:-}" ]; then
      curl -fsSL -o muzik "$MUZIK_URL"
      ses=(-ss "$MUZIK_SANIYE" -t 30 -i muzik)
      sesc=(-map 1:a -c:a aac -b:a 256k -af "afade=t=in:d=0.02,afade=t=out:st=29.2:d=0.8" -shortest)
    fi
    ffmpeg -v error -nostats -y -framerate 60 -start_number 1 -i kareler/k_%04d.jpg "${ses[@]}" \
      -filter_complex "[0:v]${SUZGEC},scale=2160:3840:flags=lanczos,fade=t=out:st=29.4:d=0.6,format=yuv420p10le[v]" -map "[v]" "${sesc[@]}" \
      -c:v libx265 -preset medium -crf 21 -x265-params log-level=error -tag:v hvc1 -movflags +faststart klip_4k60.mp4
    hiz=2250
    for gecis in 1 2; do
      if [ "$gecis" = 1 ]; then son=(-an -f null /dev/null); else son=(-map 0:a? -c:a aac -b:a 128k -movflags +faststart klip_1080p60.mp4); fi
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
  hata)
    rapor_yap
    gonder --form-string "content=**Klip hata verdi**
https://github.com/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}" -F "a=@rapor.zip" || true
    ;;
  sakla)
    rapor_yap
    ;;
esac
