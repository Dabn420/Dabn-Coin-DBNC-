// Copyright (c) 2026 The Dabn Coin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.
//
// dbncminer: the RandomX hashing engine behind DBNC Node's "Mine DBNC on this phone".
//
// DBNC Node (the app) builds block templates from its own node and talks to this program
// line by line over stdin/stdout:
//
//   in:  KEY <64 hex>                      RandomX key for the coming jobs (changes every 7 days)
//        JOB <id> <174 hex> <64 hex>        87-byte DBNC PoW blob (nonce at byte 39) and the target,
//                                           big-endian hex like getblocktemplate's "target"
//        PAUSE | QUIT
//   out: INFO flags=<n> threads=<n> mode=<fast|light>
//        READY <milliseconds>               key set up (fast mode builds a 2 GB dataset)
//        FOUND <id> <nonce> <hash hex>      a nonce whose hash is at or below the target
//        RATE <hashes per second>           every 10 seconds
//        ERR <message>
//
// A hash meets the target when, read as a little-endian 256-bit number, it is <= target
// (src/pow_randomx.cpp). The program ends when stdin closes, so it never outlives the app.

#include <randomx.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <mutex>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#if defined(__linux__)
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

namespace {

constexpr size_t BLOB_SIZE = 87;
constexpr size_t NONCE_OFFSET = 39;

std::mutex out_mutex;

void say(const std::string& line)
{
    std::lock_guard<std::mutex> lock(out_mutex);
    std::fputs(line.c_str(), stdout);
    std::fputc('\n', stdout);
    std::fflush(stdout);
}

bool from_hex(const std::string& hex, uint8_t* out, size_t len)
{
    if (hex.size() != len * 2) return false;
    for (size_t i = 0; i < len; i++) {
        unsigned v;
        if (std::sscanf(hex.c_str() + 2 * i, "%2x", &v) != 1) return false;
        out[i] = static_cast<uint8_t>(v);
    }
    return true;
}

std::string to_hex(const uint8_t* data, size_t len)
{
    static const char* digits = "0123456789abcdef";
    std::string s;
    s.reserve(len * 2);
    for (size_t i = 0; i < len; i++) {
        s += digits[data[i] >> 4];
        s += digits[data[i] & 15];
    }
    return s;
}

/** hash (little-endian number) <= target (given big-endian). */
bool meets_target(const uint8_t* hash, const uint8_t* target_be)
{
    for (int i = 0; i < 32; i++) {
        uint8_t h = hash[31 - i], t = target_be[i];
        if (h < t) return true;
        if (h > t) return false;
    }
    return true;
}

struct Job {
    std::string id;
    uint8_t blob[BLOB_SIZE];
    uint8_t target[32];
};

struct Shared {
    std::mutex m;
    std::condition_variable work_cv, idle_cv;
    bool quit{false};
    bool paused{true};
    bool have_job{false};
    int idle{0};
    Job job;
    std::atomic<uint64_t> job_gen{0};
    std::atomic<bool> stop_hashing{false};
    uint64_t key_gen{0};
    randomx_flags flags{RANDOMX_FLAG_DEFAULT};
    randomx_cache* cache{nullptr};
    randomx_dataset* dataset{nullptr};
    std::atomic<uint64_t> hashes{0};
};

void lower_priority()
{
#if defined(__linux__)
    // Keep the phone's node and screen responsive: mining threads only get spare CPU time.
    setpriority(PRIO_PROCESS, static_cast<id_t>(syscall(SYS_gettid)), 10);
#endif
}

void worker(Shared& s, unsigned index, unsigned count)
{
    lower_priority();
    randomx_vm* vm = nullptr;
    uint64_t vm_key_gen = 0;
    std::mt19937 rng(std::random_device{}() ^ (index * 2654435761u));
    while (true) {
        Job job;
        uint64_t my_job_gen, my_key_gen;
        {
            std::unique_lock<std::mutex> lock(s.m);
            while (!s.quit && (s.paused || !s.have_job)) {
                s.idle++;
                s.idle_cv.notify_all();
                s.work_cv.wait(lock);
                s.idle--;
            }
            if (s.quit) break;
            job = s.job;
            my_job_gen = s.job_gen.load();
            my_key_gen = s.key_gen;
            if (vm == nullptr || vm_key_gen != my_key_gen) {
                if (vm) randomx_destroy_vm(vm);
                vm = randomx_create_vm(s.flags, s.cache, s.dataset);
                vm_key_gen = my_key_gen;
                if (!vm) {
                    say("ERR could not create a RandomX VM (out of memory?)");
                    s.quit = true;
                    s.idle_cv.notify_all();
                    break;
                }
            }
        }
        // Each thread works its own slice of the 32-bit nonce space, from a random start.
        uint32_t span = static_cast<uint32_t>(0x100000000ULL / count);
        uint32_t nonce = index * span + (rng() % (span / 2 + 1));
        uint8_t hash[RANDOMX_HASH_SIZE];
        uint64_t local = 0;
        while (!s.stop_hashing.load(std::memory_order_relaxed) &&
               s.job_gen.load(std::memory_order_relaxed) == my_job_gen) {
            std::memcpy(job.blob + NONCE_OFFSET, &nonce, 4); // little-endian on every phone CPU
            randomx_calculate_hash(vm, job.blob, BLOB_SIZE, hash);
            if (meets_target(hash, job.target)) {
                say("FOUND " + job.id + " " + std::to_string(nonce) + " " + to_hex(hash, sizeof(hash)));
            }
            nonce++;
            if (++local == 64) {
                s.hashes.fetch_add(local, std::memory_order_relaxed);
                local = 0;
            }
        }
        s.hashes.fetch_add(local, std::memory_order_relaxed);
    }
    if (vm) randomx_destroy_vm(vm);
}

/** Stops all hashing and waits until every worker is idle (so the dataset can be rebuilt). */
void pause_all(Shared& s, unsigned threads)
{
    std::unique_lock<std::mutex> lock(s.m);
    s.paused = true;
    s.stop_hashing = true;
    s.idle_cv.wait(lock, [&] { return s.quit || s.idle == static_cast<int>(threads); });
    s.stop_hashing = false;
}

bool set_key(Shared& s, const uint8_t* key, bool fast, unsigned init_threads)
{
    auto start = std::chrono::steady_clock::now();
    if (!s.cache) {
        s.cache = randomx_alloc_cache(s.flags);
        if (!s.cache) {
            say("ERR not enough memory for the RandomX cache");
            return false;
        }
    }
    randomx_init_cache(s.cache, key, 32);
    if (fast) {
        if (!s.dataset) {
            s.dataset = randomx_alloc_dataset(s.flags);
            if (!s.dataset) {
                say("ERR not enough memory for fast mode (needs about 2.1 GB): use light mode");
                return false;
            }
        }
        unsigned long count = randomx_dataset_item_count();
        std::vector<std::thread> init;
        unsigned long step = count / init_threads;
        for (unsigned i = 0; i < init_threads; i++) {
            unsigned long first = i * step, n = i + 1 == init_threads ? count - first : step;
            init.emplace_back([&s, first, n] { randomx_init_dataset(s.dataset, s.cache, first, n); });
        }
        for (auto& t : init) t.join();
    }
    s.key_gen++;
    long ms = static_cast<long>(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now() - start).count());
    say("READY " + std::to_string(ms));
    return true;
}

} // namespace

int main(int argc, char** argv)
{
    unsigned threads = 1, init_threads = 0;
    bool fast = false;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--threads" && i + 1 < argc) threads = std::max(1, std::atoi(argv[++i]));
        else if (a == "--init-threads" && i + 1 < argc) init_threads = std::max(1, std::atoi(argv[++i]));
        else if (a == "--mode" && i + 1 < argc) fast = std::string(argv[++i]) == "fast";
        else if (a == "--help") {
            std::puts("usage: dbncminer --threads N --mode fast|light [--init-threads N]  (jobs on stdin)");
            return 0;
        }
    }
    unsigned hw = std::max(1u, std::thread::hardware_concurrency());
    if (threads > hw * 2) threads = hw * 2;
    if (init_threads == 0) init_threads = hw;

    Shared s;
    s.flags = randomx_get_flags();
    if (fast) s.flags = static_cast<randomx_flags>(s.flags | RANDOMX_FLAG_FULL_MEM);
    say("INFO flags=" + std::to_string(static_cast<int>(s.flags)) + " threads=" + std::to_string(threads) +
        " mode=" + (fast ? "fast" : "light"));

    std::vector<std::thread> pool;
    for (unsigned i = 0; i < threads; i++) pool.emplace_back(worker, std::ref(s), i, threads);

    std::atomic<bool> done{false};
    std::thread rate([&] {
        uint64_t last = 0;
        auto t0 = std::chrono::steady_clock::now();
        while (!done) {
            for (int i = 0; i < 100 && !done; i++) std::this_thread::sleep_for(std::chrono::milliseconds(100));
            uint64_t now = s.hashes.load();
            auto t1 = std::chrono::steady_clock::now();
            double secs = std::chrono::duration<double>(t1 - t0).count();
            char buf[64];
            std::snprintf(buf, sizeof(buf), "RATE %.1f", secs > 0 ? (now - last) / secs : 0.0);
            if (!done) say(buf);
            last = now;
            t0 = t1;
        }
    });

    uint8_t current_key[32];
    bool have_key = false;
    std::string line;
    int exit_code = 0;
    while (std::getline(std::cin, line)) {
        std::istringstream in(line);
        std::string cmd;
        in >> cmd;
        if (cmd == "KEY") {
            std::string hex;
            in >> hex;
            uint8_t key[32];
            if (!from_hex(hex, key, 32)) { say("ERR bad key"); continue; }
            if (have_key && std::memcmp(key, current_key, 32) == 0) { say("READY 0"); continue; }
            pause_all(s, threads);
            if (!set_key(s, key, fast, init_threads)) { exit_code = 3; break; }
            std::memcpy(current_key, key, 32);
            have_key = true;
            std::lock_guard<std::mutex> lock(s.m);
            s.paused = false;
            s.have_job = false; // a new key always comes with a new job
            s.work_cv.notify_all();
        } else if (cmd == "JOB") {
            std::string id, blob, target;
            in >> id >> blob >> target;
            Job job;
            job.id = id;
            if (!from_hex(blob, job.blob, BLOB_SIZE) || !from_hex(target, job.target, 32)) { say("ERR bad job"); continue; }
            if (!have_key) { say("ERR job before key"); continue; }
            std::lock_guard<std::mutex> lock(s.m);
            s.job = job;
            s.have_job = true;
            s.paused = false;
            s.job_gen++;
            s.work_cv.notify_all();
        } else if (cmd == "PAUSE") {
            std::lock_guard<std::mutex> lock(s.m);
            s.have_job = false;
            s.job_gen++;
        } else if (cmd == "QUIT") {
            break;
        }
    }

    {
        std::lock_guard<std::mutex> lock(s.m);
        s.quit = true;
        s.job_gen++;
        s.work_cv.notify_all();
    }
    for (auto& t : pool) t.join();
    done = true;
    rate.join();
    if (s.dataset) randomx_release_dataset(s.dataset);
    if (s.cache) randomx_release_cache(s.cache);
    return exit_code;
}
