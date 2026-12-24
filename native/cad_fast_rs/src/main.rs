use std::collections::HashSet;
use std::env;
use std::fs;
use std::path::Path;
use std::time::Instant;

// Minimal pure-Rust SHA-256 (FIPS 180-4) so binary builds completely offline with zero crates.
const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

fn sha256_hex(data: &[u8]) -> String {
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];

    let bit_len = (data.len() as u64) * 8;
    let mut padded = Vec::with_capacity(data.len() + 72);
    padded.extend_from_slice(data);
    padded.push(0x80);
    while (padded.len() % 64) != 56 {
        padded.push(0);
    }
    padded.extend_from_slice(&bit_len.to_be_bytes());

    let mut w = [0u32; 64];
    for chunk in padded.chunks_exact(64) {
        for i in 0..16 {
            w[i] = u32::from_be_bytes([
                chunk[i * 4],
                chunk[i * 4 + 1],
                chunk[i * 4 + 2],
                chunk[i * 4 + 3],
            ]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }

        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);

            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }

        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
        h[5] = h[5].wrapping_add(f);
        h[6] = h[6].wrapping_add(g);
        h[7] = h[7].wrapping_add(hh);
    }

    let mut out = String::with_capacity(64);
    for word in h {
        out.push_str(&format!("{word:08x}"));
    }
    out
}

#[inline]
fn f32_from_le(bytes: &[u8], off: usize) -> f32 {
    f32::from_le_bytes([bytes[off], bytes[off + 1], bytes[off + 2], bytes[off + 3]])
}

#[inline]
fn quantize(v: f32) -> i64 {
    (v as f64 * 1000.0).round() as i64
}

#[inline]
fn tri_area(v0: [f32; 3], v1: [f32; 3], v2: [f32; 3]) -> f64 {
    let ax = (v1[0] - v0[0]) as f64;
    let ay = (v1[1] - v0[1]) as f64;
    let az = (v1[2] - v0[2]) as f64;
    let bx = (v2[0] - v0[0]) as f64;
    let by = (v2[1] - v0[1]) as f64;
    let bz = (v2[2] - v0[2]) as f64;
    let cx = ay * bz - az * by;
    let cy = az * bx - ax * bz;
    let cz = ax * by - ay * bx;
    0.5 * (cx * cx + cy * cy + cz * cz).sqrt()
}

fn float32_ulp(val: f64) -> f64 {
    if !val.is_finite() {
        return f64::INFINITY;
    }
    let f = val.abs().min(f32::MAX as f64) as f32;
    let bits = f.to_bits() & 0x7FFF_FFFF;
    if bits == 0x7F80_0000 {
        return f64::INFINITY;
    }
    let next = if bits < 0x7F7F_FFFF {
        f32::from_bits(bits + 1)
    } else {
        f32::from_bits(bits - 1)
    };
    ((next as f64) - (f as f64)).abs()
}

fn analyze_stl(path: &Path) -> Result<String, String> {
    let t_read = Instant::now();
    let data = fs::read(path).map_err(|e| format!("read error: {e}"))?;
    let read_ms = t_read.elapsed().as_secs_f64() * 1000.0;

    let sha256 = sha256_hex(&data);
    let t_parse = Instant::now();

    let mut is_binary = false;
    let mut declared: usize = 0;
    if data.len() >= 84 {
        declared = u32::from_le_bytes([data[80], data[81], data[82], data[83]]) as usize;
        if data.len() == 84 + 50 * declared {
            is_binary = true;
        }
    }

    let mut min_b = [f64::INFINITY; 3];
    let mut max_b = [f64::NEG_INFINITY; 3];
    let mut tri_count: usize = 0;
    let mut degenerate: usize = 0;
    let mut dup_tris: usize = 0;
    let mut unique_verts: HashSet<[i64; 3]> = HashSet::new();
    let mut unique_tris: HashSet<[[i64; 3]; 3]> = HashSet::new();
    let track_dupes = !is_binary || declared <= 500_000;

    if is_binary {
        tri_count = declared;
        if track_dupes {
            unique_verts.reserve(declared.min(200_000));
            unique_tris.reserve(declared);
        }
        let mut off = 84usize;
        for _ in 0..declared {
            let v0 = [f32_from_le(&data, off + 12), f32_from_le(&data, off + 16), f32_from_le(&data, off + 20)];
            let v1 = [f32_from_le(&data, off + 24), f32_from_le(&data, off + 28), f32_from_le(&data, off + 32)];
            let v2 = [f32_from_le(&data, off + 36), f32_from_le(&data, off + 40), f32_from_le(&data, off + 44)];
            off += 50;

            for v in [v0, v1, v2] {
                for k in 0..3 {
                    let fv = v[k] as f64;
                    if fv < min_b[k] { min_b[k] = fv; }
                    if fv > max_b[k] { max_b[k] = fv; }
                }
            }
            if tri_area(v0, v1, v2) <= 1e-12 {
                degenerate += 1;
            }
            if track_dupes {
                let q0 = [quantize(v0[0]), quantize(v0[1]), quantize(v0[2])];
                let q1 = [quantize(v1[0]), quantize(v1[1]), quantize(v1[2])];
                let q2 = [quantize(v2[0]), quantize(v2[1]), quantize(v2[2])];
                unique_verts.insert(q0);
                unique_verts.insert(q1);
                unique_verts.insert(q2);
                let mut sig = [q0, q1, q2];
                sig.sort_unstable();
                if !unique_tris.insert(sig) {
                    dup_tris += 1;
                }
            }
        }
    } else {
        let text = String::from_utf8_lossy(&data);
        let mut verts: Vec<[f32; 3]> = Vec::with_capacity(3);
        for line in text.lines() {
            let s = line.trim();
            if let Some(rest) = s.strip_prefix("vertex ") {
                let mut it = rest.split_whitespace();
                if let (Some(xs), Some(ys), Some(zs)) = (it.next(), it.next(), it.next()) {
                    if let (Ok(x), Ok(y), Ok(z)) = (xs.parse::<f32>(), ys.parse::<f32>(), zs.parse::<f32>()) {
                        let v = [x, y, z];
                        for k in 0..3 {
                            let fv = v[k] as f64;
                            if fv < min_b[k] { min_b[k] = fv; }
                            if fv > max_b[k] { max_b[k] = fv; }
                        }
                        verts.push(v);
                        if verts.len() == 3 {
                            tri_count += 1;
                            if tri_area(verts[0], verts[1], verts[2]) <= 1e-12 {
                                degenerate += 1;
                            }
                            if track_dupes {
                                let q0 = [quantize(verts[0][0]), quantize(verts[0][1]), quantize(verts[0][2])];
                                let q1 = [quantize(verts[1][0]), quantize(verts[1][1]), quantize(verts[1][2])];
                                let q2 = [quantize(verts[2][0]), quantize(verts[2][1]), quantize(verts[2][2])];
                                unique_verts.insert(q0);
                                unique_verts.insert(q1);
                                unique_verts.insert(q2);
                                let mut sig = [q0, q1, q2];
                                sig.sort_unstable();
                                if !unique_tris.insert(sig) {
                                    dup_tris += 1;
                                }
                            }
                            verts.clear();
                        }
                    }
                }
            }
        }
    }

    let parse_ms = t_parse.elapsed().as_secs_f64() * 1000.0;
    let has_bbox = tri_count > 0 && min_b[0].is_finite();
    let max_abs = if has_bbox {
        min_b.iter().chain(max_b.iter()).fold(0.0f64, |acc, v| acc.max(v.abs()))
    } else {
        0.0
    };
    let ulp = float32_ulp(max_abs);
    let risk = if ulp >= 1.0 {
        "critical"
    } else if ulp >= 0.1 {
        "high"
    } else if ulp >= 0.01 {
        "medium"
    } else {
        "low"
    };

    let json = if has_bbox {
        format!(
            "{{\"engine\":\"rust_native\",\"encoding\":\"{}\",\"size_bytes\":{},\"source_sha256\":\"{}\",\"triangles\":{},\"unique_quantized_vertices\":{},\"degenerate_triangles\":{},\"duplicate_triangles\":{},\"tracking_complete\":{},\"bbox\":{{\"min\":[{:.4},{:.4},{:.4}],\"max\":[{:.4},{:.4},{:.4}],\"size\":[{:.4},{:.4},{:.4}],\"max_abs_coord\":{:.4}}},\"float32_ulp\":{:.8},\"precision_risk\":\"{}\",\"read_time_ms\":{:.4},\"parse_time_ms\":{:.4}}}",
            if is_binary { "binary" } else { "ascii" },
            data.len(),
            sha256,
            tri_count,
            if track_dupes { unique_verts.len().to_string() } else { "null".to_string() },
            degenerate,
            if track_dupes { dup_tris.to_string() } else { "null".to_string() },
            track_dupes,
            min_b[0], min_b[1], min_b[2],
            max_b[0], max_b[1], max_b[2],
            max_b[0] - min_b[0], max_b[1] - min_b[1], max_b[2] - min_b[2],
            max_abs,
            ulp,
            risk,
            read_ms,
            parse_ms,
        )
    } else {
        format!(
            "{{\"engine\":\"rust_native\",\"encoding\":\"{}\",\"size_bytes\":{},\"source_sha256\":\"{}\",\"triangles\":0,\"unique_quantized_vertices\":0,\"degenerate_triangles\":0,\"duplicate_triangles\":0,\"tracking_complete\":true,\"bbox\":null,\"float32_ulp\":0.0,\"precision_risk\":\"low\",\"read_time_ms\":{:.4},\"parse_time_ms\":{:.4}}}",
            if is_binary { "binary" } else { "ascii" },
            data.len(),
            sha256,
            read_ms,
            parse_ms,
        )
    };
    Ok(json)
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 3 || args[1] != "stl" {
        eprintln!("usage: cad_fast_rs stl <path>");
        std::process::exit(2);
    }
    match analyze_stl(Path::new(&args[2])) {
        Ok(out) => println!("{out}"),
        Err(err) => {
            eprintln!("{err}");
            std::process::exit(1);
        }
    }
}
