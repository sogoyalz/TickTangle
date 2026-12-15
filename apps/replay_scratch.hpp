#pragma once

#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <filesystem>
#include <limits>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <type_traits>

#include <sys/types.h>
#include <unistd.h>

// Private binary storage for one process. Public replay receipts remain TSV.
template <typename Record>
class ScratchLog {
    static_assert(std::is_trivially_copyable_v<Record>);

public:
    ScratchLog() : file_(open_scratch()) {}

    [[nodiscard]] std::uint64_t size() const noexcept { return size_; }

    void append(std::span<const Record> records) {
        write(size_, records);
        size_ += records.size();
    }

    void append(const Record& record) { append(std::span(&record, 1)); }

    void overwrite(std::uint64_t index, const Record& record) {
        if (index >= size_) {
            throw std::logic_error("invalid replay scratch overwrite");
        }
        write(index, std::span(&record, 1));
    }

    void flush() {
        if (writing_ && std::fflush(file_.get()) != 0) {
            throw std::runtime_error("could not flush replay scratch file");
        }
    }

    void read(std::uint64_t index, std::span<Record> records) {
        if (index > size_ || records.size() > size_ - index) {
            throw std::logic_error("invalid replay scratch read range");
        }
        position(index, false);
        if (std::fread(records.data(), sizeof(Record), records.size(), file_.get()) != records.size()) {
            throw std::runtime_error("could not read replay scratch file");
        }
        position_ += records.size();
    }

    [[nodiscard]] Record at(std::uint64_t index) {
        Record record{};
        read(index, std::span(&record, 1));
        return record;
    }

private:
    static constexpr auto max_records = static_cast<std::uint64_t>(std::numeric_limits<off_t>::max()) /
                                        sizeof(Record);

    static std::FILE* open_scratch() {
        auto path = (std::filesystem::temp_directory_path() / "ticktangle-replay-XXXXXX").string();
        const auto fd = ::mkstemp(path.data());
        if (fd < 0) {
            throw std::runtime_error("could not create replay scratch file in " + path);
        }
        // Keep the private file open but remove its name, even if replay is interrupted.
        if (::unlink(path.c_str()) != 0) {
            ::close(fd);
            throw std::runtime_error("could not unlink replay scratch file " + path);
        }
        const auto file = ::fdopen(fd, "w+b");
        if (!file) {
            ::close(fd);
            throw std::runtime_error("could not open replay scratch stream");
        }
        return file;
    }

    void position(std::uint64_t index, bool writing) {
        if (index != position_ || writing != writing_) {
            if (::fseeko(file_.get(), static_cast<off_t>(index * sizeof(Record)), SEEK_SET) != 0) {
                throw std::runtime_error("could not seek replay scratch file");
            }
            position_ = index;
            writing_ = writing;
        }
    }

    void write(std::uint64_t index, std::span<const Record> records) {
        if (records.size() > max_records - index) {
            throw std::runtime_error("replay scratch file exceeds supported size");
        }
        position(index, true);
        if (std::fwrite(records.data(), sizeof(Record), records.size(), file_.get()) != records.size()) {
            throw std::runtime_error("could not write replay scratch file");
        }
        position_ += records.size();
    }

    struct CloseFile {
        void operator()(std::FILE* file) const noexcept { std::fclose(file); }
    };

    std::unique_ptr<std::FILE, CloseFile> file_;
    std::uint64_t position_ = 0;
    std::uint64_t size_ = 0;
    bool writing_ = false;
};
