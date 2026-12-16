#ifndef INC_CALIBRATION_HPP_
#define INC_CALIBRATION_HPP_
#include <cstdint>
#include "acquisition.hpp"
#include <atomic>


struct CalibrationCoeffs
{
	float chx_a;
	float chx_b;
	float chy_a;
	float chy_b;
};


class calibration
{
public:
	bool start_calibration(uint32_t n_samples, float x_ref, float y_ref,
	                       uint32_t settle_blocks = 2, TaskHandle_t notify = nullptr);
	bool process_block(const RawMeasBlock& block, XY& out);
	bool is_calibrating() const;
	bool last_ok() const { return ok_; }
	XY apply_corrections(XY raw) const;
	const CalibrationCoeffs& coeffs() const { return coeffs_; }

private:
	enum class State : uint8_t { IDLE, START, SETTLE_GND, COLLECT_GND, SETTLE_VGEN, COLLECT_VGEN };

	void finish(bool ok);

	CalibrationCoeffs coeffs_ = {1.0f, -1.73f, 1.0f, -1.637f};
	XY raw_zero_ = {1.73f, 1.637f};

	std::atomic<State> state_{State::IDLE};
	uint32_t n_target_ = 0, settle_blocks_ = 1, counter_ = 0;
	XY acc_ = {0, 0};
	float x_ref_ = 0, y_ref_ = 0;
	bool ok_ = false;
	TaskHandle_t notify_ = nullptr;
	AfeMuxConfig saved_mux_;
};


#endif /* INC_CALIBRATION_HPP_ */
