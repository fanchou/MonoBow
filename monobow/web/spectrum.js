function paintSpectrum(row, duration, target) {
  const c = $("spec"),
    g = c.getContext("2d"),
    a = dataBytes(row.spec);
  const w = (c.width = 750),
    h = (c.height = 320),
    tmp = document.createElement("canvas");
  tmp.width = a.length / 160;
  tmp.height = 160;
  const v = tmp.getContext("2d"),
    img = v.createImageData(tmp.width, 160);
  const stops = [
    [9, 17, 28],
    [23, 44, 71],
    [24, 85, 105],
    [44, 177, 173],
    [133, 243, 204],
    [255, 204, 117],
  ];
  for (let i = 0; i < a.length; i++) {
    const k = 4 * ((159 - (i % 160)) * tmp.width + Math.floor(i / 160)),
      t = a[i] / 51,
      b = Math.min(4, Math.floor(t));
    for (let j = 0; j < 3; j++)
      img.data[k + j] = stops[b][j] + (stops[b + 1][j] - stops[b][j]) * (t - b);
    img.data[k + 3] = 255;
  }
  v.putImageData(img, 0, 0);
  g.drawImage(tmp, 0, 0, w, h - 12);
  g.fillStyle = "#e7fffc28";
  for (let j = 1; j < 5; j++) g.fillRect((w * j) / 5, 0, 1, h);
  for (let j = 1; j < 4; j++) g.fillRect(0, ((h - 12) * j) / 4, w, 1);
  g.fillStyle = "#d4ebe3aa";
  for (let j = 0; j < w; j += 14)
    g.fillRect(j, (h - 12) * (1 - target / 4000), 6, 1);
  g.fillStyle = "#223241";
  g.fillRect(0, h - 10, w, 10);
  row.ear.forEach(([t, f, d, c, b, m]) => {
    if (
      duration === 0.5
        ? t >= 0.22 && t <= 0.38
        : t >= 0.3 && t <= duration - 0.2
    ) {
      g.fillStyle = m ? "#58d1b0" : "#e69865";
      g.fillRect(
        Math.round(((t - 0.01) * w) / duration),
        h - 10,
        Math.ceil((0.02 * w) / duration),
        10,
      );
    }
  });
}
