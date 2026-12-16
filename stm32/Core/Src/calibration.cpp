#include "calibration.hpp"
#include <cmath>

constexpr float ADC_VREF = 3.3f;
constexpr float ADC_MAX  = 4095.0f;

static XY block_mean(const RawMeasBlock& b)
{
	uint32_t sx = 0, sy = 0;
	for (size_t i = 0; i < b.raw_x.size(); ++i)
	{
		sx += b.raw_x[i];
		sy += b.raw_y[i];
	}
	const float k = ADC_VREF / ADC_MAX / b.raw_x.size();
	return { sx * k, sy * k };
}


bool calibration::start_calibration(uint32_t n_samples, float x_ref, float y_ref,
                                    uint32_t settle_blocks, TaskHandle_t notify)
{
	if (n_samples == 0 || is_calibrating()) return false;
	n_target_ = n_samples;
	settle_blocks_ = settle_blocks ? settle_blocks : 1;
	x_ref_ = x_ref;  y_ref_ = y_ref;
	notify_ = notify;
	ok_ = false;
	state_.store(State::START, std::memory_order_release);
	return true;
}

bool calibration::is_calibrating() const
{
	return state_.load(std::memory_order_acquire) != State::IDLE;
}

XY calibration::apply_corrections(XY raw) const
{
	return { coeffs_.chx_a * raw.x + coeffs_.chx_b,
	         coeffs_.chy_a * raw.y + coeffs_.chy_b };
}

void calibration::finish(bool ok)
{
	afe_set_input_source(saved_mux_);
	ok_ = ok;
	state_.store(State::IDLE, std::memory_order_release);
	if (notify_) xTaskNotifyGive(notify_);
}

bool calibration::process_block(const RawMeasBlock& block, XY& out)
{
	const XY raw = block_mean(block);

	switch (state_.load(std::memory_order_acquire))
	{
	case State::IDLE:
		out = apply_corrections(raw);
		return false;

	case State::START:
	{
		saved_mux_ = afe_get_input_source();
		AfeMuxConfig m = AfePresets::AFE_SRC_GND;
		m.att = saved_mux_.att;
		afe_set_input_source(m);
		counter_ = settle_blocks_;
		state_.store(State::SETTLE_GND, std::memory_order_release);
		return true;
	}

	case State::SETTLE_GND:
	case State::SETTLE_VGEN:
		if (--counter_ == 0)
		{
			acc_ = {0, 0};
			counter_ = 0;
			state_.store(state_.load() == State::SETTLE_GND ? State::COLLECT_GND : State::COLLECT_VGEN,
			             std::memory_order_release);
		}
		return true;

	case State::COLLECT_GND:
		acc_.x += raw.x;  acc_.y += raw.y;
		if (++counter_ >= n_target_)
		{
			raw_zero_ = { acc_.x / n_target_, acc_.y / n_target_ };
			AfeMuxConfig m = AfePresets::AFE_SRC_VGEN;
			m.att = saved_mux_.att;
			afe_set_input_source(m);
			counter_ = settle_blocks_;
			state_.store(State::SETTLE_VGEN, std::memory_order_release);
		}
		return true;

	case State::COLLECT_VGEN:
		acc_.x += raw.x;  acc_.y += raw.y;
		if (++counter_ >= n_target_)
		{
			const float dx = acc_.x / n_target_ - raw_zero_.x;
			const float dy = acc_.y / n_target_ - raw_zero_.y;
			const float d   = std::hypot(dx, dy);
			const float ref = std::hypot(x_ref_, y_ref_);
			if (d < 1e-6f || ref < 1e-9f)
			{
				finish(false);
				return true;
			}
			const float g = ref / d;
			coeffs_.chx_a = coeffs_.chy_a = g;
			coeffs_.chx_b = -g * raw_zero_.x;
			coeffs_.chy_b = -g * raw_zero_.y;
			finish(true);
		}
		return true;
	}
	return false;
}
