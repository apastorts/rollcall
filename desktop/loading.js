for (let i = 0; i < 32; i++) {
  const cell = document.createElement("i");
  cell.style.animationDelay = `${i * 45}ms`;
  document.getElementById("board").append(cell);
}
