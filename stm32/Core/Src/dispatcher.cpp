#include "dispatcher.hpp"
#include "frame.hpp"
#include "commands.hpp"
#include <array>
#include <span>
#include <cstdint>
#include <cstddef>

constexpr size_t DISPATCHER_NUM_ENTRIES = 64;

static std::array<DispatchCallbackFunction, DISPATCHER_NUM_ENTRIES> callback_table{};

bool dispatch_register_callback(CmdID id, DispatchCallbackFunction cb_function)
{
    const auto index = static_cast<size_t>(id);
    if (index >= DISPATCHER_NUM_ENTRIES || cb_function == nullptr)
    {
        return false;
    }
    callback_table[index] = cb_function;
    return true;
}

void dispatch_frame(const frame::ParsedFrame& rx_frame)
{
    const auto index = static_cast<size_t>(rx_frame.header.cmd);
    if (index >= DISPATCHER_NUM_ENTRIES)
    {
        return;
    }

    const auto cb = callback_table[index];
    if (cb != nullptr)
    {
        std::span<const uint8_t> payload{ rx_frame.payload.data(), rx_frame.header.payload_len };
        cb(payload);
    }
}
