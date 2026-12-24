// Cad-Lab C++20 Sidecar Mesh Topology & Watertightness Checker
// Optional OpenCASCADE (OCCT 8.0.2 + jemalloc) support via -DENABLE_OCCT=ON in CMakeLists.txt

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string>
#include <unordered_map>
#include <vector>

struct QPoint {
    int64_t x, y, z;
    bool operator==(const QPoint& o) const { return x == o.x && y == o.y && z == o.z; }
    bool operator<(const QPoint& o) const {
        if (x != o.x) return x < o.x;
        if (y != o.y) return y < o.y;
        return z < o.z;
    }
};

struct EdgeKey {
    QPoint a, b;
    bool operator==(const EdgeKey& o) const { return a == o.a && b == o.b; }
};

struct EdgeHash {
    size_t operator()(const EdgeKey& e) const {
        auto h = [](int64_t v) -> uint64_t {
            uint64_t x = static_cast<uint64_t>(v);
            x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
            x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
            return x ^ (x >> 31);
        };
        uint64_t s = h(e.a.x) ^ (h(e.a.y) << 1) ^ (h(e.a.z) << 2);
        s ^= h(e.b.x + 17) ^ (h(e.b.y + 31) << 1) ^ (h(e.b.z + 47) << 2);
        return static_cast<size_t>(s);
    }
};

static inline QPoint quantize(const float v[3]) {
    return {
        static_cast<int64_t>(std::llround(static_cast<double>(v[0]) * 1000.0)),
        static_cast<int64_t>(std::llround(static_cast<double>(v[1]) * 1000.0)),
        static_cast<int64_t>(std::llround(static_cast<double>(v[2]) * 1000.0)),
    };
}

static inline EdgeKey make_edge(const QPoint& p1, const QPoint& p2) {
    return (p1 < p2) ? EdgeKey{p1, p2} : EdgeKey{p2, p1};
}

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cerr << "usage: cad_sidecar <binary.stl>\n";
        return 2;
    }

    auto t0 = std::chrono::steady_clock::now();
    std::ifstream ifs(argv[1], std::ios::binary | std::ios::ate);
    if (!ifs) {
        std::cerr << "failed to open file\n";
        return 1;
    }
    auto fsize = static_cast<size_t>(ifs.tellg());
    if (fsize < 84) {
        std::cerr << "file too small to be binary STL\n";
        return 1;
    }
    ifs.seekg(0, std::ios::beg);
    std::vector<uint8_t> buf(fsize);
    ifs.read(reinterpret_cast<char*>(buf.data()), static_cast<std::streamsize>(fsize));

    uint32_t tri_count = 0;
    std::memcpy(&tri_count, buf.data() + 80, 4);
    if (fsize != 84ULL + 50ULL * static_cast<size_t>(tri_count)) {
        std::cerr << "not a valid binary STL (size mismatch)\n";
        return 1;
    }

    auto t_parse = std::chrono::steady_clock::now();
    std::unordered_map<EdgeKey, uint32_t, EdgeHash> edge_counts;
    edge_counts.reserve(static_cast<size_t>(tri_count) * 2);

    size_t degenerate = 0;
    double signed_vol = 0.0;
    double min_b[3] = {std::numeric_limits<double>::infinity(), std::numeric_limits<double>::infinity(), std::numeric_limits<double>::infinity()};
    double max_b[3] = {-std::numeric_limits<double>::infinity(), -std::numeric_limits<double>::infinity(), -std::numeric_limits<double>::infinity()};

    size_t off = 84;
    for (uint32_t i = 0; i < tri_count; ++i) {
        float v[3][3];
        std::memcpy(v, buf.data() + off + 12, 36);
        off += 50;

        for (int p = 0; p < 3; ++p) {
            for (int k = 0; k < 3; ++k) {
                double fv = v[p][k];
                if (fv < min_b[k]) min_b[k] = fv;
                if (fv > max_b[k]) max_b[k] = fv;
            }
        }

        double ax = v[1][0] - v[0][0], ay = v[1][1] - v[0][1], az = v[1][2] - v[0][2];
        double bx = v[2][0] - v[0][0], by = v[2][1] - v[0][1], bz = v[2][2] - v[0][2];
        double cx = ay * bz - az * by, cy = az * bx - ax * bz, cz = ax * by - ay * bx;
        if (0.5 * std::sqrt(cx * cx + cy * cy + cz * cz) <= 1e-12) {
            ++degenerate;
        }

        // Signed tetrahedron volume contribution
        double v0x = v[0][0], v0y = v[0][1], v0z = v[0][2];
        double v1x = v[1][0], v1y = v[1][1], v1z = v[1][2];
        double v2x = v[2][0], v2y = v[2][1], v2z = v[2][2];
        double cross_x = v1y * v2z - v1z * v2y;
        double cross_y = v1z * v2x - v1x * v2z;
        double cross_z = v1x * v2y - v1y * v2x;
        signed_vol += (v0x * cross_x + v0y * cross_y + v0z * cross_z) / 6.0;

        QPoint q0 = quantize(v[0]), q1 = quantize(v[1]), q2 = quantize(v[2]);
        edge_counts[make_edge(q0, q1)]++;
        edge_counts[make_edge(q1, q2)]++;
        edge_counts[make_edge(q2, q0)]++;
    }

    size_t boundary_edges = 0;
    size_t non_manifold_edges = 0;
    for (const auto& kv : edge_counts) {
        if (kv.second == 1) ++boundary_edges;
        else if (kv.second > 2) ++non_manifold_edges;
    }

    auto t_end = std::chrono::steady_clock::now();
    double read_ms = std::chrono::duration<double, std::milli>(t_parse - t0).count();
    double parse_ms = std::chrono::duration<double, std::milli>(t_end - t_parse).count();
    bool watertight = (tri_count > 0 && boundary_edges == 0 && non_manifold_edges == 0);

    std::cout << std::fixed << std::setprecision(4)
              << "{\"engine\":\"cpp_sidecar\""
              << ",\"triangles\":" << tri_count
              << ",\"degenerate_triangles\":" << degenerate
              << ",\"unique_edges\":" << edge_counts.size()
              << ",\"boundary_edges\":" << boundary_edges
              << ",\"non_manifold_edges\":" << non_manifold_edges
              << ",\"watertight\":" << (watertight ? "true" : "false")
              << ",\"signed_volume\":" << std::fabs(signed_vol)
              << ",\"read_time_ms\":" << read_ms
              << ",\"parse_time_ms\":" << parse_ms
              << "}\n";
    return 0;
}
