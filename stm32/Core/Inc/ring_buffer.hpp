#ifndef INC_RING_BUFFER_HPP_
#define INC_RING_BUFFER_HPP_

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <array>
#include <atomic>

template <size_t SIZE>
class RingBuffer
{
public:
    size_t push_bulk(const uint8_t* src, size_t len)
    {
        size_t head = head_.load(std::memory_order_relaxed);
        size_t tail = tail_.load(std::memory_order_acquire);
        size_t free_space = (tail + SIZE - head - 1) % SIZE;
        size_t n = (len < free_space) ? len : free_space;

        for (size_t i = 0; i < n; ++i)
        {
            buffer_[head] = src[i];
            head = (head + 1) % SIZE;
        }
        head_.store(head, std::memory_order_release);

        if (n < len)
        {
        	overflow_count_ = overflow_count_ + 1;
        }
        return n;
    }

    size_t available() const
    {
        size_t head = head_.load(std::memory_order_acquire);
        size_t tail = tail_.load(std::memory_order_relaxed);
        return (head + SIZE - tail) % SIZE;
    }

    bool pop(uint8_t& byte)
    {
        if (available() == 0) return false;
        size_t tail = tail_.load(std::memory_order_relaxed);
        byte = buffer_[tail];
        tail_.store((tail + 1) % SIZE, std::memory_order_release);
        return true;
    }

    bool drop(size_t bytes)
    {
        if (bytes > available()) return false;
        size_t tail = tail_.load(std::memory_order_relaxed);
        tail_.store((tail + bytes) % SIZE, std::memory_order_release);
        return true;
    }

    bool peek(uint8_t* dst, size_t bytes) const
    {
        if (dst == nullptr || bytes > available()) return false;
        size_t tail = tail_.load(std::memory_order_relaxed);
        size_t to_end = SIZE - tail;

        if (bytes <= to_end)
        {
            std::memcpy(dst, &buffer_[tail], bytes);
        }
        else
        {
            std::memcpy(dst, &buffer_[tail], to_end);
            std::memcpy(dst + to_end, &buffer_[0], bytes - to_end);
        }
        return true;
    }

    uint32_t overflow_count() const { return overflow_count_; }

private:
    std::array<uint8_t, SIZE> buffer_{};
    std::atomic<size_t> head_{0};
    std::atomic<size_t> tail_{0};
    volatile uint32_t overflow_count_{0};
};

#endif /* INC_RING_BUFFER_HPP_ */
