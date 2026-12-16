#ifndef INC_DISPATCHER_HPP_
#define INC_DISPATCHER_HPP_
#include "frame.hpp"
#include "commands.hpp"
#include <span>
#include <cstdint>

using DispatchCallbackFunction = void (*)(std::span<const uint8_t> payload);


bool dispatch_register_callback(CmdID id, DispatchCallbackFunction cb_function);
void dispatch_frame(const frame::ParsedFrame& frame);



#endif /* INC_DISPATCHER_HPP_ */
