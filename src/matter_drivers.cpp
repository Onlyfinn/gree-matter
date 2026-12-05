#include <matter_drivers.h>

#include <app-common/zap-generated/attributes/Accessors.h>
#include <app/data-model/Nullable.h>
#include <FreeRTOS.h>
#include <semphr.h>
#include <task.h>

#include "gree_board_port.h"

namespace {

namespace OnOff = chip::app::Clusters::OnOff;
namespace Thermostat = chip::app::Clusters::Thermostat;
using SystemMode = Thermostat::SystemModeEnum;

constexpr chip::EndpointId endpoint = 1;
SemaphoreHandle_t bus;
bool reporting;  // Accessed only under the CHIP stack lock.

SystemMode to_matter(GreeMode mode)
{
    switch (mode) {
    case GREE_MODE_AUTO: return SystemMode::kAuto;
    case GREE_MODE_COOL: return SystemMode::kCool;
    case GREE_MODE_DRY: return SystemMode::kDry;
    case GREE_MODE_FAN: return SystemMode::kFanOnly;
    case GREE_MODE_HEAT: return SystemMode::kHeat;
    case GREE_MODE_UNKNOWN: return SystemMode::kOff;
    }
    return SystemMode::kOff;
}

void report(const GreeSnapshot *snapshot)
{
    chip::DeviceLayer::PlatformMgr().LockChipStack();
    reporting = true;
    chip::app::DataModel::Nullable<int16_t> temperature;
    if (snapshot && snapshot->has_room_temp) {
        temperature.SetNonNull(snapshot->room_centi_c);
    }
    Thermostat::Attributes::LocalTemperature::Set(endpoint, temperature);
    if (snapshot) {
        OnOff::Attributes::OnOff::Set(endpoint, snapshot->powered);
        const auto mode = snapshot->powered ? to_matter(snapshot->mode) : SystemMode::kOff;
        Thermostat::Attributes::SystemMode::Set(endpoint, mode);
        if (snapshot->has_target && !snapshot->antifrost &&
            snapshot->target_centi_c >= GREE_MIN_CENTI_C &&
            snapshot->target_centi_c <= GREE_MAX_CENTI_C) {
            if (mode == SystemMode::kCool)
                Thermostat::Attributes::OccupiedCoolingSetpoint::Set(endpoint, snapshot->target_centi_c);
            if (mode == SystemMode::kHeat)
                Thermostat::Attributes::OccupiedHeatingSetpoint::Set(endpoint, snapshot->target_centi_c);
        }
    }
    reporting = false;
    chip::DeviceLayer::PlatformMgr().UnlockChipStack();
}

bool read_request(const AppEvent &event, GreeRequest &request)
{
    const auto &path = event.path;
    if (path.mEndpointId != endpoint) return false;
    if (path.mClusterId == OnOff::Id && path.mAttributeId == OnOff::Attributes::OnOff::Id) {
        request.operation = GREE_WRITE_POWER;
        request.power = event.value._u8 != 0;
        return true;
    }
    if (path.mClusterId != Thermostat::Id) return false;
    switch (path.mAttributeId) {
    case Thermostat::Attributes::SystemMode::Id:
        switch (static_cast<SystemMode>(event.value._u8)) {
        case SystemMode::kOff:
            request.operation = GREE_WRITE_POWER;
            request.power = false;
            return true;
        case SystemMode::kCool:
        case SystemMode::kHeat:
            request.operation = GREE_WRITE_MODE;
            request.mode = event.value._u8 == static_cast<uint8_t>(SystemMode::kCool) ?
                GREE_MODE_COOL : GREE_MODE_HEAT;
            return true;
        default:
            return false;
        }
    case Thermostat::Attributes::OccupiedCoolingSetpoint::Id:
        request.operation = GREE_WRITE_COOLING_TARGET;
        break;
    case Thermostat::Attributes::OccupiedHeatingSetpoint::Id:
        request.operation = GREE_WRITE_HEATING_TARGET;
        break;
    default:
        return false;
    }
    request.target_centi_c = event.value._i16;
    return true;
}

void refresh_task(void *)
{
    for (;;) {
        if (xSemaphoreTake(bus, pdMS_TO_TICKS(700)) == pdTRUE) {
            GreeSnapshot live{};
            report(gree_board_read(&live) ? &live : nullptr);
            xSemaphoreGive(bus);
        }
        vTaskDelay(pdMS_TO_TICKS(2500));
    }
}

}  // namespace

bool gree_matter_reporting()
{
    return reporting;
}

CHIP_ERROR matter_driver_room_aircon_init()
{
    report(nullptr);
    if (!gree_board_init()) return CHIP_ERROR_INCORRECT_STATE;
    bus = xSemaphoreCreateMutex();
    if (!bus) return CHIP_ERROR_NO_MEMORY;
    if (xTaskCreate(refresh_task, "gree_status", 1200, nullptr, tskIDLE_PRIORITY + 1, nullptr) != pdPASS) {
        vSemaphoreDelete(bus);
        bus = nullptr;
        return CHIP_ERROR_NO_MEMORY;
    }
    return CHIP_NO_ERROR;
}

void matter_driver_uplink_update_handler(AppEvent *event)
{
    if (!event || !bus || xSemaphoreTake(bus, pdMS_TO_TICKS(700)) != pdTRUE) return;
    GreeSnapshot live{};
    GreeRequest request{};
    bool known = gree_board_read(&live);
    if (known && read_request(*event, request) && gree_decide(&live, &request) == GREE_REQUEST_SEND) {
        gree_board_write(&request);
        known = gree_board_read(&live);
    }
    report(known ? &live : nullptr);
    xSemaphoreGive(bus);
}

void matter_driver_downlink_update_handler(AppEvent *) {}
void matter_driver_on_identify_start(Identify *) {}
void matter_driver_on_identify_stop(Identify *) {}
void matter_driver_on_trigger_effect(Identify *) {}
