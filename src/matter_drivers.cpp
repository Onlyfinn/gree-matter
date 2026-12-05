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
GreeMatterView view{false, GREE_MODE_UNKNOWN, false, 0, 2400, 2100};  // Guarded by bus.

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

void report()
{
    chip::DeviceLayer::PlatformMgr().LockChipStack();
    reporting = true;
    chip::app::DataModel::Nullable<int16_t> temperature;
    if (view.has_room_temp) {
        temperature.SetNonNull(view.room_centi_c);
    }
    Thermostat::Attributes::LocalTemperature::Set(endpoint, temperature);
    OnOff::Attributes::OnOff::Set(endpoint, view.powered);
    Thermostat::Attributes::SystemMode::Set(endpoint, to_matter(view.mode));
    Thermostat::Attributes::OccupiedCoolingSetpoint::Set(endpoint, view.cooling_target_centi_c);
    Thermostat::Attributes::OccupiedHeatingSetpoint::Set(endpoint, view.heating_target_centi_c);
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
            gree_board_synchronize(&view, nullptr);
            report();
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
    GreeRequest request{};
    gree_board_synchronize(&view, read_request(*event, request) ? &request : nullptr);
    report();
    xSemaphoreGive(bus);
}

void matter_driver_downlink_update_handler(AppEvent *) {}
void matter_driver_on_identify_start(Identify *) {}
void matter_driver_on_identify_stop(Identify *) {}
void matter_driver_on_trigger_effect(Identify *) {}
