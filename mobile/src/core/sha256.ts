const K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function rotr(value: number, bits: number): number {
  return (value >>> bits) | (value << (32 - bits));
}

function processBlock(hash: Uint32Array, block: Uint8Array): void {
  const view = new DataView(block.buffer, block.byteOffset, 64);
  const w = new Uint32Array(64);
  for (let i = 0; i < 16; i += 1) w[i] = view.getUint32(i * 4);
  for (let i = 16; i < 64; i += 1) {
    const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
    const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
    w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
  }
  let a = hash[0], b = hash[1], c = hash[2], d = hash[3];
  let e = hash[4], f = hash[5], g = hash[6], h = hash[7];
  for (let i = 0; i < 64; i += 1) {
    const s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
    const ch = (e & f) ^ (~e & g);
    const temp1 = (h + s1 + ch + K[i] + w[i]) >>> 0;
    const s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
    const maj = (a & b) ^ (a & c) ^ (b & c);
    const temp2 = (s0 + maj) >>> 0;
    h = g; g = f; f = e; e = (d + temp1) >>> 0;
    d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
  }
  hash[0] = (hash[0] + a) >>> 0;
  hash[1] = (hash[1] + b) >>> 0;
  hash[2] = (hash[2] + c) >>> 0;
  hash[3] = (hash[3] + d) >>> 0;
  hash[4] = (hash[4] + e) >>> 0;
  hash[5] = (hash[5] + f) >>> 0;
  hash[6] = (hash[6] + g) >>> 0;
  hash[7] = (hash[7] + h) >>> 0;
}

export class Sha256Hasher {
  private hash = Uint32Array.of(
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
    0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
  );
  private buffer = new Uint8Array(64);
  private buffered = 0;
  private length = 0;
  private done = false;

  update(data: Uint8Array): void {
    if (this.done) throw new Error("This hash is already finished.");
    this.length += data.length;
    let offset = 0;
    if (this.buffered) {
      const take = Math.min(64 - this.buffered, data.length);
      this.buffer.set(data.subarray(0, take), this.buffered);
      this.buffered += take;
      offset = take;
      if (this.buffered === 64) {
        processBlock(this.hash, this.buffer);
        this.buffered = 0;
      }
    }
    while (offset + 64 <= data.length) {
      processBlock(this.hash, data.subarray(offset, offset + 64));
      offset += 64;
    }
    if (offset < data.length) {
      const rest = data.subarray(offset);
      this.buffer.set(rest, 0);
      this.buffered = rest.length;
    }
  }

  hex(): string {
    if (!this.done) this.finish();
    const out = new Uint8Array(32);
    const view = new DataView(out.buffer);
    for (let i = 0; i < 8; i += 1) view.setUint32(i * 4, this.hash[i]);
    return [...out].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  }

  private finish(): void {
    const bits = this.length * 8;
    const pad = new Uint8Array(64 + 8);
    pad[0] = 0x80;
    let padLen = 1;
    const mod = (this.buffered + 1) % 64;
    const zeros = mod <= 56 ? 56 - mod : 56 + (64 - mod);
    padLen += zeros;
    const view = new DataView(pad.buffer);
    const high = Math.floor(bits / 0x100000000);
    view.setUint32(padLen, high);
    view.setUint32(padLen + 4, bits >>> 0);
    padLen += 8;
    const extra = pad.subarray(0, padLen);
    // Finish without counting the padding as message bytes.
    let offset = 0;
    if (this.buffered) {
      const take = Math.min(64 - this.buffered, extra.length);
      this.buffer.set(extra.subarray(0, take), this.buffered);
      this.buffered += take;
      offset = take;
      if (this.buffered === 64) {
        processBlock(this.hash, this.buffer);
        this.buffered = 0;
      }
    }
    while (offset + 64 <= extra.length) {
      processBlock(this.hash, extra.subarray(offset, offset + 64));
      offset += 64;
    }
    if (offset !== extra.length) throw new Error("SHA-256 padding did not fill a block.");
    this.done = true;
  }
}

export function sha256Hex(data: Uint8Array): string {
  const hasher = new Sha256Hasher();
  hasher.update(data);
  return hasher.hex();
}
