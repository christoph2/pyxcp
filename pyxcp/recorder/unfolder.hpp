
#ifndef RECORDER_UNFOLDER_HPP
#define RECORDER_UNFOLDER_HPP

#include <any>
#include <array>
#include <bit>
#include <charconv>
#include <cstring>
#include <iostream>
#include <limits>
#include <map>
#if __has_include(<stdfloat>)
    #include <stdfloat>
#endif
#include <variant>
#include <memory>

#include "daqlist.hpp"
#include "helper.hpp"
#include "mcobject.hpp"
#include "writer.hpp"

using measurement_value_t    = std::variant<std::int64_t, std::uint64_t, long double, std::string>;
using measurement_tuple_t    = std::tuple<std::uint16_t, std::uint64_t, std::uint64_t, std::vector<measurement_value_t>>;
using measurement_callback_t = std::function<void(std::uint16_t, std::uint64_t, std::uint64_t, std::vector<measurement_value_t>)>;

template<typename Ty>
auto get_value(blob_t const * buf, std::uint64_t offset) -> Ty {
    return *reinterpret_cast<Ty const *>(&buf[offset]);
}

template<typename Ty>
auto get_value_swapped(blob_t const * buf, std::uint64_t offset) -> Ty {
    return _bswap(get_value<Ty>(buf, offset));
}

#if HAS_FLOAT16 == 1
template<>
auto get_value<std::float16_t>(blob_t const * buf, std::uint64_t offset) -> std::float16_t {
    auto tmp = get_value<std::uint16_t>(buf, offset);

    return std::bit_cast<std::float16_t>(tmp);
}
#endif

#if HAS_BFLOAT16 == 1
template<>
auto get_value<std::bfloat16_t>(blob_t const * buf, std::uint64_t offset) -> std::bfloat16_t {
    auto tmp = get_value<std::uint16_t>(buf, offset);

    return std::bit_cast<std::bfloat16_t>(tmp);
}
#endif

template<>
auto get_value<float>(blob_t const * buf, std::uint64_t offset) -> float {
    auto tmp = get_value<std::uint32_t>(buf, offset);

    return std::bit_cast<float>(tmp);
}

template<>
auto get_value<double>(blob_t const * buf, std::uint64_t offset) -> double {
    auto tmp = get_value<std::uint64_t>(buf, offset);

    return std::bit_cast<double>(tmp);
}

#if HAS_FLOAT16 == 1
template<>
auto get_value_swapped<std::float16_t>(blob_t const * buf, std::uint64_t offset) -> std::float16_t {
    auto tmp = get_value_swapped<std::uint16_t>(buf, offset);

    return std::bit_cast<std::float16_t>(tmp);
}
#endif

#if HAS_BFLOAT16 == 1
template<>
auto get_value_swapped<std::bfloat16_t>(blob_t const * buf, std::uint64_t offset) -> std::bfloat16_t {
    auto tmp = get_value_swapped<std::uint16_t>(buf, offset);

    return std::bit_cast<std::bfloat16_t>(tmp);
}
#endif

template<>
auto get_value_swapped<float>(blob_t const * buf, std::uint64_t offset) -> float {
    auto tmp = get_value_swapped<std::uint32_t>(buf, offset);

    return std::bit_cast<float>(tmp);
}

template<>
auto get_value_swapped<double>(blob_t const * buf, std::uint64_t offset) -> double {
    auto tmp = get_value_swapped<std::uint64_t>(buf, offset);

    return std::bit_cast<double>(tmp);
}

template<>
auto get_value<std::int16_t>(blob_t const * buf, std::uint64_t offset) -> std::int16_t {
    return static_cast<std::int16_t>(get_value<uint16_t>(buf, offset));
}

template<>
auto get_value_swapped<std::int16_t>(blob_t const * buf, std::uint64_t offset) -> std::int16_t {
    return static_cast<std::int16_t>(get_value_swapped<uint16_t>(buf, offset));
}

template<>
auto get_value<std::int32_t>(blob_t const * buf, std::uint64_t offset) -> std::int32_t {
    return static_cast<std::int32_t>(get_value<uint32_t>(buf, offset));
}

template<>
auto get_value_swapped<std::int32_t>(blob_t const * buf, std::uint64_t offset) -> std::int32_t {
    return static_cast<std::int32_t>(get_value_swapped<uint32_t>(buf, offset));
}

template<>
auto get_value<std::int64_t>(blob_t const * buf, std::uint64_t offset) -> std::int64_t {
    return static_cast<std::int64_t>(get_value<uint64_t>(buf, offset));
}

template<>
auto get_value_swapped<std::int64_t>(blob_t const * buf, std::uint64_t offset) -> std::int64_t {
    return static_cast<std::int64_t>(get_value_swapped<uint64_t>(buf, offset));
}

/////////////////////////////////////////////////////
/////////////////////////////////////////////////////
template<typename Ty>
void set_value(blob_t* buf, std::uint64_t offset, Ty value) {
    ::memcpy(&buf[offset], &value, sizeof(Ty));
}

template<typename Ty>
void set_value_swapped(blob_t* buf, std::uint64_t offset, Ty value) {
    set_value<Ty>(buf, offset, _bswap(value));
}

template<>
void set_value<std::int8_t>(blob_t* buf, std::uint64_t offset, std::int8_t value) {
    buf[offset] = static_cast<blob_t>(value);
}

template<>
void set_value<std::uint8_t>(blob_t* buf, std::uint64_t offset, std::uint8_t value) {
    buf[offset] = static_cast<blob_t>(value);
}

template<>
void set_value<std::int16_t>(blob_t* buf, std::uint64_t offset, std::int16_t value) {
    set_value<std::uint16_t>(buf, offset, static_cast<std::uint16_t>(value));
}

template<>
void set_value_swapped<std::int16_t>(blob_t* buf, std::uint64_t offset, std::int16_t value) {
    set_value_swapped<std::uint16_t>(buf, offset, static_cast<std::uint16_t>(value));
}

template<>
void set_value<std::int32_t>(blob_t* buf, std::uint64_t offset, std::int32_t value) {
    set_value<std::uint32_t>(buf, offset, static_cast<std::uint32_t>(value));
}

template<>
void set_value_swapped<std::int32_t>(blob_t* buf, std::uint64_t offset, std::int32_t value) {
    set_value_swapped<std::uint32_t>(buf, offset, static_cast<std::uint32_t>(value));
}

template<>
void set_value<std::int64_t>(blob_t* buf, std::uint64_t offset, std::int64_t value) {
    set_value<std::uint64_t>(buf, offset, static_cast<std::uint64_t>(value));
}

template<>
void set_value_swapped<std::int64_t>(blob_t* buf, std::uint64_t offset, std::int64_t value) {
    set_value_swapped<std::uint64_t>(buf, offset, static_cast<std::uint64_t>(value));
}

#if HAS_FLOAT16 == 1
template<>
void set_value<std::float16_t>(blob_t* buf, std::uint64_t offset, std::float16_t value) {
    // set_value<std::uint16_t>(buf, offset, *reinterpret_cast<std::uint16_t*>(&value));
    set_value<std::uint16_t>(buf, offset, std::bit_cast<std::uint16_t>(value));
}

template<>
void set_value_swapped<std::float16_t>(blob_t* buf, std::uint64_t offset, std::float16_t value) {
    // set_value_swapped<std::uint16_t>(buf, offset, *reinterpret_cast<std::uint16_t*>(&value));
    set_value_swapped<std::uint16_t>(buf, offset, std::bit_cast<std::uint16_t>(value));
}
#endif

#if HAS_BFLOAT16 == 1
template<>
void set_value<std::bfloat16_t>(blob_t* buf, std::uint64_t offset, std::bfloat16_t value) {
    // set_value<std::uint16_t>(buf, offset, *reinterpret_cast<std::uint16_t*>(&value));
    set_value<std::uint16_t>(buf, offset, std::bit_cast<std::uint16_t>(value));
}

template<>
void set_value_swapped<std::bfloat16_t>(blob_t* buf, std::uint64_t offset, std::bfloat16_t value) {
    // set_value_swapped<std::uint16_t>(buf, offset, *reinterpret_cast<std::uint16_t*>(&value));
    set_value_swapped<std::uint16_t>(buf, offset, std::bit_cast<std::uint16_t>(value));
}
#endif

template<>
void set_value<float>(blob_t* buf, std::uint64_t offset, float value) {
    // set_value<std::uint32_t>(buf, offset, *reinterpret_cast<std::uint32_t*>(&value));
    set_value<std::uint32_t>(buf, offset, std::bit_cast<std::uint32_t>(value));
}

template<>
void set_value_swapped<float>(blob_t* buf, std::uint64_t offset, float value) {
    // set_value_swapped<std::uint32_t>(buf, offset, *reinterpret_cast<std::uint32_t*>(&value));
    set_value_swapped<std::uint32_t>(buf, offset, std::bit_cast<std::uint32_t>(value));
}

template<>
void set_value<double>(blob_t* buf, std::uint64_t offset, double value) {
    // set_value<std::uint64_t>(buf, offset, *reinterpret_cast<std::uint64_t*>(&value));
    set_value<std::uint64_t>(buf, offset, std::bit_cast<std::uint64_t>(value));
}

template<>
void set_value_swapped<double>(blob_t* buf, std::uint64_t offset, double value) {
    // set_value_swapped<std::uint64_t>(buf, offset, *reinterpret_cast<std::uint64_t*>(&value));
    set_value_swapped<std::uint64_t>(buf, offset, std::bit_cast<std::uint64_t>(value));
}

/*
** Get primitive datatypes, consider byte-order.
*/
struct Getter {
    Getter() = default;

    explicit Getter(bool requires_swap, std::uint8_t id_size, std::uint8_t ts_size) : m_id_size(id_size), m_ts_size(ts_size) {
        m_requires_swap = requires_swap;
        int8  = get_value<std::int8_t>;
        uint8 = get_value<std::uint8_t>;

        if (requires_swap) {
            int16   = get_value_swapped<std::int16_t>;
            int32   = get_value_swapped<std::int32_t>;
            int64   = get_value_swapped<std::int64_t>;
            uint16  = get_value_swapped<std::uint16_t>;
            uint32  = get_value_swapped<std::uint32_t>;
            uint64  = get_value_swapped<std::uint64_t>;
            float_  = get_value_swapped<float>;
            double_ = get_value_swapped<double>;
#if HAS_FLOAT16 == 1
            float16 = get_value_swapped<std::float16_t>;
#endif
#if HAS_BFLOAT16 == 1
            bfloat16 = get_value_swapped<std::bfloat16_t>;
#endif
        } else {
            int16   = get_value<std::int16_t>;
            int32   = get_value<std::int32_t>;
            int64   = get_value<std::int64_t>;
            uint16  = get_value<std::uint16_t>;
            uint32  = get_value<std::uint32_t>;
            uint64  = get_value<std::uint64_t>;
            float_  = get_value<float>;
            double_ = get_value<double>;
#if HAS_FLOAT16 == 1
            float16 = get_value<std::float16_t>;
#endif
#if HAS_BFLOAT16 == 1
            bfloat16 = get_value<std::bfloat16_t>;
#endif
        }
    }

    std::uint32_t get_timestamp(blob_t const * buf, std::uint8_t ts_size, std::uint16_t offset) const {
        switch (ts_size) {
            case 0:
                return 0;
            case 1:
                return uint8(buf, offset);
            case 2:
                return uint16(buf, offset);
            case 4:
                return uint32(buf, offset);
            default:
                throw std::runtime_error("Unsupported timestamp size: " + std::to_string(ts_size));
        }
    }

    std::uint32_t get_timestamp(blob_t const * buf) const {
        return get_timestamp(buf, m_ts_size, m_id_size);
    }

    measurement_value_t reader(std::uint16_t tp, blob_t const * buf, std::uint16_t offset) const {
        switch (tp) {
            case 0:
                return static_cast<std::uint64_t >(uint8(buf, offset));
            case 1:
                return int8(buf, offset);
            case 2:
                return static_cast<std::uint64_t >(uint16(buf, offset));
            case 3:
                return int16(buf, offset);
            case 4:
                return static_cast<std::uint64_t >(uint32(buf, offset));
            case 5:
                return int32(buf, offset);
            case 6:
                return uint64(buf, offset);
            case 7:
                return int64(buf, offset);
            case 8:
                return float_(buf, offset);
            case 9:
                return double_(buf, offset);
#if HAS_FLOAT16 == 1
            case 10:
                return float16(buf, offset);
#endif
#if HAS_BFLOAT16 == 1
            case 11:
                return bfloat16(buf, offset);
#endif
            default:
                throw std::runtime_error("Unsupported data type: " + std::to_string(tp));
        }
    }

    void set_first_pids(const std::vector<std::shared_ptr<DaqListBase>>& daq_lists, const std::vector<std::uint16_t>& first_pids) {
        m_first_pids = first_pids;

        if (m_id_size == 1) {
            // In case of 1-byte ID field (absolute ODT number) we need a mapping.
            std::uint16_t daq_list_num = 0;
            for (const auto& daq_list : daq_lists) {
                auto first_pid = m_first_pids[daq_list_num];

                for (std::uint16_t idx = first_pid; idx < daq_list->get_odt_count() + first_pid; ++idx) {
                    m_odt_to_daq_map[idx] = { daq_list_num, (idx - first_pid) };
                }
                daq_list_num++;
            }
        }
    }

    std::tuple<std::uint16_t, std::uint16_t> get_id(blob_t const * buf) {
        std::uint16_t odt_num = 0;

        switch (m_id_size) {
            case 1:
                odt_num = uint8(buf, 0);           // Get 1-byte ODT number...
                if (auto it = m_odt_to_daq_map.find(odt_num); it != m_odt_to_daq_map.end()) {
                    return it->second;
                }
                return {(std::numeric_limits<std::uint16_t>::max)(), 0};
            case 2:
                return { uint8(buf, 1), uint8(buf, 0) };
            case 3:
                return { uint16(buf, 1), uint8(buf, 0) };
            case 4:
                return { uint16(buf, 2), uint8(buf, 0) };
            default:
                throw std::runtime_error("Unsupported ID size: " + std::to_string(m_id_size));
        }
    }

    std::uint8_t                                                           m_id_size;
    std::uint8_t                                                           m_ts_size;
    std::function<std::int8_t(blob_t const * buf, std::uint64_t offset)>   int8;
    std::function<std::uint8_t(blob_t const * buf, std::uint64_t offset)>  uint8;
    std::function<std::int16_t(blob_t const * buf, std::uint64_t offset)>  int16;
    std::function<std::int32_t(blob_t const * buf, std::uint64_t offset)>  int32;
    std::function<std::int64_t(blob_t const * buf, std::uint64_t offset)>  int64;
    std::function<std::uint16_t(blob_t const * buf, std::uint64_t offset)> uint16;
    std::function<std::uint32_t(blob_t const * buf, std::uint64_t offset)> uint32;
    std::function<std::uint64_t(blob_t const * buf, std::uint64_t offset)> uint64;
    std::function<float(blob_t const * buf, std::uint64_t offset)>         float_;
    std::function<double(blob_t const * buf, std::uint64_t offset)>        double_;
#if HAS_FLOAT16 == 1
    std::function<std::float16_t(blob_t const * buf, std::uint64_t offset)> float16;
#endif
#if HAS_BFLOAT16 == 1
    std::function<std::bfloat16_t(blob_t const * buf, std::uint64_t offset)> bfloat16;
#endif
    std::vector<std::uint16_t>                                        m_first_pids;
    std::map<std::uint16_t, std::tuple<std::uint16_t, std::uint16_t>> m_odt_to_daq_map;
    bool                                                              m_requires_swap;
};

//////////////////////////////////////////////////////////////////////////////////////////////
struct Setter {
    Setter() = default;

    explicit Setter(bool requires_swap, std::uint8_t id_size, std::uint8_t ts_size) : m_id_size(id_size), m_ts_size(ts_size) {
        int8  = set_value<std::int8_t>;
        uint8 = set_value<std::uint8_t>;

        if (requires_swap) {
            int16   = set_value_swapped<std::int16_t>;
            int32   = set_value_swapped<std::int32_t>;
            int64   = set_value_swapped<std::int64_t>;
            uint16  = set_value_swapped<std::uint16_t>;
            uint32  = set_value_swapped<std::uint32_t>;
            uint64  = set_value_swapped<std::uint64_t>;
            float_  = set_value_swapped<float>;
            double_ = set_value_swapped<double>;
#if HAS_FLOAT16 == 1
            float16 = set_value_swapped<std::float16_t>;
#endif
#if HAS_BFLOAT16 == 1
            bfloat16 = set_value_swapped<std::bfloat16_t>;
#endif
        } else {
            int16   = set_value<std::int16_t>;
            int32   = set_value<std::int32_t>;
            int64   = set_value<std::int64_t>;
            uint16  = set_value<std::uint16_t>;
            uint32  = set_value<std::uint32_t>;
            uint64  = set_value<std::uint64_t>;
            float_  = set_value<float>;
            double_ = set_value<double>;
#if HAS_FLOAT16 == 1
            float16 = set_value<std::float16_t>;
#endif
#if HAS_BFLOAT16 == 1
            bfloat16 = set_value<std::bfloat16_t>;
#endif
        }
    }

    void set_timestamp(blob_t* buf, std::uint32_t timestamp) {
        switch (m_ts_size) {
            case 0:
                break;
            case 1:
                uint8(buf, m_id_size, timestamp);
                break;
            case 2:
                uint16(buf, m_id_size, timestamp);
                break;
            case 4:
                uint32(buf, m_id_size, timestamp);
                break;
            default:
                throw std::runtime_error("Unsupported timestamp size: " + std::to_string(m_ts_size));
        }
    }

    void writer(std::uint16_t tp, blob_t* buf, std::uint16_t offset, const measurement_value_t& value) {
        switch (tp) {
            case 0:
                uint8(buf, offset, static_cast<std::uint8_t>(std::get<std::uint64_t>(value)));
                break;
            case 1:
                int8(buf, offset, static_cast<std::int8_t>(std::get<std::int64_t>(value)));
                break;
            case 2:
                uint16(buf, offset, static_cast<std::uint16_t>(std::get<std::uint64_t>(value)));
                break;
            case 3:
                int16(buf, offset, static_cast<std::int16_t>(std::get<std::int64_t>(value)));
                break;
            case 4:
                uint32(buf, offset, static_cast<std::uint32_t>(std::get<std::uint64_t>(value)));
                break;
            case 5:
                int32(buf, offset, static_cast<std::int32_t>(std::get<std::int64_t>(value)));
                break;
            case 6:
                uint64(buf, offset, std::get<std::uint64_t>(value));
                break;
            case 7:
                int64(buf, offset, std::get<std::int64_t>(value));
                break;
            case 8:
                float_(buf, offset, static_cast<float>(std::get<long double>(value)));
                break;
            case 9:
                double_(buf, offset, static_cast<double>(std::get<long double>(value)));
                break;
#if HAS_FLOAT16 == 1
            case 10:
                float16(buf, offset, static_cast<std::float16_t>(std::get<long double>(value)));
                break;
#endif
#if HAS_BFLOAT16 == 1
            case 11:
                bfloat16(buf, offset, static_cast<std::bfloat16_t>(std::get<long double>(value)));
                break;
#endif
            default:
                throw std::runtime_error("Unsupported data type: " + std::to_string(tp));
        }
    }

#if 0
    std::tuple<std::uint16_t, std::uint16_t> set_id(blob_t const * buf) {
        std::uint16_t odt_num = 0;

        switch (m_id_size) {
            case 1:
                odt_num = uint8(buf, 0);           // Get 1-byte ODT number...
                return m_odt_to_daq_map[odt_num];  // ...and return mapped values.
            case 2:
                return { uint8(buf, 1), uint8(buf, 0) };
            case 3:
                return { uint16(buf, 1), uint8(buf, 0) };
            case 4:
                return { uint16(buf, 2), uint8(buf, 0) };
            default:
                throw std::runtime_error("Unsupported ID size: " + std::to_string(m_id_size));
        }
    }
#endif
    std::uint8_t                                                          m_id_size;
    std::uint8_t                                                          m_ts_size;
    std::function<void(blob_t* buf, std::uint64_t offset, std::int8_t)>   int8;
    std::function<void(blob_t* buf, std::uint64_t offset, std::uint8_t)>  uint8;
    std::function<void(blob_t* buf, std::uint64_t offset, std::int16_t)>  int16;
    std::function<void(blob_t* buf, std::uint64_t offset, std::int32_t)>  int32;
    std::function<void(blob_t* buf, std::uint64_t offset, std::int64_t)>  int64;
    std::function<void(blob_t* buf, std::uint64_t offset, std::uint16_t)> uint16;
    std::function<void(blob_t* buf, std::uint64_t offset, std::uint32_t)> uint32;
    std::function<void(blob_t* buf, std::uint64_t offset, std::uint64_t)> uint64;
    std::function<void(blob_t* buf, std::uint64_t offset, float)>         float_;
    std::function<void(blob_t* buf, std::uint64_t offset, double)>        double_;
#if HAS_FLOAT16 == 1
    std::function<void(blob_t* buf, std::uint64_t offset, std::float16_t)> float16;
#endif
#if HAS_BFLOAT16 == 1
    std::function<void(blob_t* buf, std::uint64_t offset, std::bfloat16_t)> bfloat16;
#endif
    std::map<std::uint16_t, std::tuple<std::uint16_t, std::uint16_t>> m_odt_to_daq_map;
};

//////////////////////////////////////////////////////////////////////////////////////////////

struct MeasurementParameters {
    MeasurementParameters() = default;

    MeasurementParameters(MeasurementParameters&&)                 = default;
    MeasurementParameters(const MeasurementParameters&)            = default;
    MeasurementParameters& operator=(MeasurementParameters&&)      = default;
    MeasurementParameters& operator=(const MeasurementParameters&) = default;

    explicit MeasurementParameters(
        std::uint8_t byte_order, std::uint8_t id_field_size, bool timestamps_supported, bool ts_fixed, bool prescaler_supported,
        bool selectable_timestamps, double ts_scale_factor, std::uint8_t ts_size, std::uint16_t min_daq,
        const TimestampInfo& timestamp_info, const EventInfo& event_info, const std::vector<std::shared_ptr<DaqListBase>>& daq_lists, const std::vector<std::uint16_t>& first_pids
    ) :
        m_byte_order(byte_order),
        m_id_field_size(id_field_size),
        m_timestamps_supported(timestamps_supported),
        m_ts_fixed(ts_fixed),
        m_prescaler_supported(prescaler_supported),
        m_selectable_timestamps(selectable_timestamps),
        m_ts_scale_factor(ts_scale_factor),
        m_ts_size(ts_size),
        m_min_daq(min_daq),
        m_timestamp_info(timestamp_info),
        m_event_info(event_info),
        m_daq_lists(daq_lists),
        m_first_pids(first_pids) {
    }

    std::string dumps() const {
        std::stringstream ss;

        ss << to_binary<std::uint8_t>(m_byte_order);
        ss << to_binary<std::uint8_t>(m_id_field_size);
        ss << to_binary<bool>(m_timestamps_supported);
        ss << to_binary<bool>(m_ts_fixed);
        ss << to_binary<bool>(m_prescaler_supported);
        ss << to_binary<bool>(m_selectable_timestamps);
        ss << to_binary<double>(m_ts_scale_factor);
        ss << to_binary<std::uint8_t>(m_ts_size);
        ss << to_binary<std::uint16_t>(m_min_daq);
        std::size_t dl_count = m_daq_lists.size();
        ss << to_binary<std::uint64_t>(dl_count);
        ////
        ss << to_binary<std::uint64_t>(m_timestamp_info.get_timestamp_ns());
        ss << to_binary_str(m_timestamp_info.get_timezone());
        ss << to_binary<std::int16_t>(m_timestamp_info.get_utc_offset());
        ss << to_binary<std::int16_t>(m_timestamp_info.get_dst_offset());
        ////
        ss << to_binary<std::uint64_t>(m_event_info.get_event_cycle_ns());
        ////

        for (const auto& daq_list : m_daq_lists) {
            ss << daq_list->dumps();
        }

        std::size_t fp_count = m_first_pids.size();
        ss << to_binary<std::uint64_t>(fp_count);
        for (const auto& fp : m_first_pids) {
            ss << to_binary<std::uint16_t>(fp);
        }

        return to_binary<std::uint64_t>(std::size(ss.str())) + ss.str();
    }

    auto get_byte_order() const noexcept {
        return m_byte_order;
    }

    auto get_id_field_size() const noexcept {
        return m_id_field_size;
    }

    auto get_timestamps_supported() const noexcept {
        return m_timestamps_supported;
    }

    auto get_ts_fixed() const noexcept {
        return m_ts_fixed;
    }

    auto get_prescaler_supported() const noexcept {
        return m_prescaler_supported;
    }

    auto get_selectable_timestamps() const noexcept {
        return m_selectable_timestamps;
    }

    auto get_ts_scale_factor() const noexcept {
        return m_ts_scale_factor;
    }

    auto get_ts_size() const noexcept {
        return m_ts_size;
    }

    auto get_min_daq() const noexcept {
        return m_min_daq;
    }

    auto get_timestamp_info() const noexcept {
        return m_timestamp_info;
    }

    auto get_event_info() const noexcept {
        return m_event_info;
    }

    auto get_daq_lists() const noexcept {
        return m_daq_lists;
    }

    auto get_first_pids() const noexcept {
        return m_first_pids;
    }

#undef max  // Thanks to Windows.

    auto get_overflow_value() const -> std::uint64_t {
        std::uint64_t ov_value{};
        switch (m_ts_size) {
            case 0:
                return 0ULL;
            case 1:
                ov_value = std::numeric_limits<std::uint8_t>::max();
                break;
            case 2:
                ov_value = std::numeric_limits<std::uint16_t>::max();
                break;
            case 4:
                ov_value = std::numeric_limits<std::uint32_t>::max();
                break;
//            case 8:
//                ov_value = std::numeric_limits<std::uint64_t>::max() + 1;
//                break;
            default:
                throw std::runtime_error("Invalid timestamp size");
        }
        ov_value++;
        ov_value = static_cast<std::uint64_t>(ov_value * m_ts_scale_factor);
        return ov_value;
    }

    std::uint8_t               m_byte_order;
    std::uint8_t               m_id_field_size;
    bool                       m_timestamps_supported;
    bool                       m_ts_fixed;
    bool                       m_prescaler_supported;
    bool                       m_selectable_timestamps;
    double                     m_ts_scale_factor;
    std::uint8_t               m_ts_size;
    std::uint16_t              m_min_daq;
    TimestampInfo              m_timestamp_info;
    EventInfo                  m_event_info;
    std::vector<std::shared_ptr<DaqListBase>> m_daq_lists;
    std::vector<std::uint16_t> m_first_pids;
};

class Deserializer {
   public:

    explicit Deserializer(const std::string& buf) : m_buf(buf) {
    }

    MeasurementParameters run() {
        std::uint8_t               byte_order;
        std::uint8_t               id_field_size;
        bool                       timestamps_supported;
        bool                       ts_fixed;
        bool                       prescaler_supported;
        bool                       selectable_timestamps;
        double                     ts_scale_factor;
        std::uint8_t               ts_size;
        std::uint16_t              min_daq;
        std::uint64_t              dl_count;
        std::vector<std::shared_ptr<DaqListBase>> daq_lists;
        std::uint64_t              fp_count;
        std::uint64_t              timestamp_ns;
        std::int16_t               utc_offset;
        std::int16_t               dst_offset;
        std::string                timezone;
        std::uint64_t              event_cycle_ns;
        std::vector<std::uint16_t> first_pids;
        // TimestampInfo              timestamp_info{ 0 };

        byte_order            = from_binary<std::uint8_t>();
        id_field_size         = from_binary<std::uint8_t>();
        timestamps_supported  = from_binary<bool>();
        ts_fixed              = from_binary<bool>();
        prescaler_supported   = from_binary<bool>();
        selectable_timestamps = from_binary<bool>();
        ts_scale_factor       = from_binary<double>();
        ts_size               = from_binary<std::uint8_t>();
        min_daq               = from_binary<std::uint16_t>();
        dl_count              = from_binary<std::uint64_t>();
        timestamp_ns = from_binary<std::uint64_t>();
        timezone = from_binary_str();
        utc_offset = from_binary<std::int16_t>();
        dst_offset = from_binary<std::int16_t>();

        TimestampInfo timestamp_info{ timestamp_ns, timezone, utc_offset, dst_offset };

        event_cycle_ns = from_binary<std::uint64_t>();
        EventInfo event_info{ event_cycle_ns };

        for (std::size_t i = 0; i < dl_count; i++) {
			auto discr = from_binary<std::uint8_t>();

			if (discr == 1) {
				daq_lists.push_back(create_daq_list());
			} else if (discr == 2) {
				daq_lists.push_back(create_predefined_daq_list());
			} else if (discr == 3) {
				daq_lists.push_back(create_daq_list(true));
            } else {
                throw std::runtime_error("Unsupported DAQ list metadata type");
			}
        }

        fp_count = from_binary<std::uint64_t>();
        for (std::size_t i = 0; i < fp_count; i++) {
            first_pids.push_back(from_binary<std::uint16_t>());
        }

        return MeasurementParameters(
            byte_order, id_field_size, timestamps_supported, ts_fixed, prescaler_supported, selectable_timestamps, ts_scale_factor,
            ts_size, min_daq, timestamp_info, event_info, daq_lists, first_pids
        );
    }

   protected:

    std::shared_ptr<DaqListBase> create_daq_list(bool fragmented = false) {
        std::string              name;
        std::uint16_t            event_num;
        std::uint8_t             prescaler;
        bool                     stim;
        bool                     enable_timestamps;
        std::vector<McObject>    measurements;
        std::vector<Bin>         measurements_opt;
        std::vector<std::string> header_names;

        std::uint16_t odt_count;
        std::uint16_t total_entries;
        std::uint16_t total_length;

        flatten_odts_t flatten_odts;

        std::vector<DaqList::daq_list_initialzer_t> initializer_list{};

        name              = from_binary_str();
        event_num         = from_binary<std::uint16_t>();
        stim              = from_binary<bool>();
        enable_timestamps = from_binary<bool>();
        std::uint8_t priority = from_binary<std::uint8_t>();
        prescaler         = from_binary<std::uint8_t>();

        /* packed_mode / packed_ts_mode / packed_sample_count are written by DaqList::dumps() */
        from_binary<std::uint8_t>();   // packed_mode  (not used by decoder)
        from_binary<std::uint8_t>();   // packed_ts_mode (not used by decoder)
        from_binary<std::uint16_t>();  // packed_sample_count (not used by decoder)

        odt_count     = from_binary<std::uint16_t>();  // not used
        total_entries = from_binary<std::uint16_t>();  // not used
        total_length  = from_binary<std::uint16_t>();  // not used

        std::size_t meas_size = from_binary<std::uint64_t>();
        for (std::size_t i = 0; i < meas_size; ++i) {
            auto meas = create_mc_object();
            measurements.push_back(meas);
            initializer_list.push_back({ meas.get_name(), meas.get_address(), meas.get_ext(), meas.get_data_type() });
        }

        std::size_t meas_opt_size = from_binary<std::uint64_t>();
        for (std::size_t i = 0; i < meas_opt_size; ++i) {
            measurements_opt.emplace_back(create_bin());
        }

        std::size_t hname_size = from_binary<std::uint64_t>();
        for (std::size_t i = 0; i < hname_size; ++i) {
            auto header = from_binary_str();
            header_names.push_back(header);
        }

        auto dl = std::make_shared<DaqList>(name, event_num, stim, enable_timestamps, initializer_list, priority, prescaler);
        if (fragmented) {
            fragment_layout_t layout;
            auto odt_count = from_binary<std::uint64_t>();
            if (odt_count > 255) {
                throw std::runtime_error("Invalid fragmented DAQ ODT count");
            }
            for (std::size_t i = 0; i < odt_count; ++i) {
                auto capacity = from_binary<std::uint16_t>();
                auto entry_count = from_binary<std::uint64_t>();
                if (entry_count > 255) {
                    throw std::runtime_error("Invalid fragmented DAQ entry count");
                }
                std::vector<fragment_entry_t> entries;
                for (std::size_t j = 0; j < entry_count; ++j) {
                    auto index = from_binary<std::uint16_t>();
                    auto offset = from_binary<std::uint16_t>();
                    auto length = from_binary<std::uint16_t>();
                    entries.emplace_back(index, offset, length);
                }
                layout.emplace_back(capacity, std::move(entries));
            }
            dl->set_fragment_layout(layout);
        } else {
            dl->set_measurements_opt(measurements_opt);
        }
        return dl;
    }

    std::shared_ptr<DaqListBase> create_predefined_daq_list() {
        std::string              name;
        std::uint16_t            event_num;
        std::uint8_t             priority;
        std::uint8_t             prescaler;
        bool                     stim;
        bool                     enable_timestamps;
        std::vector<Bin>         measurements_opt;
        std::vector<std::string> header_names;
        PredefinedDaqList::predefined_daq_list_initializer_t odts;
        std::uint16_t odt_count;
        std::uint16_t total_entries;
        std::uint16_t total_length;

        name              = from_binary_str();
        event_num         = from_binary<std::uint16_t>();
        stim              = from_binary<bool>();
        enable_timestamps = from_binary<bool>();
        priority          = from_binary<std::uint8_t>();
        prescaler         = from_binary<std::uint8_t>();

        /* packed_mode / packed_ts_mode / packed_sample_count are written by PredefinedDaqList::dumps() */
        from_binary<std::uint8_t>();   // packed_mode  (not used by decoder)
        from_binary<std::uint8_t>();   // packed_ts_mode (not used by decoder)
        from_binary<std::uint16_t>();  // packed_sample_count (not used by decoder)

        odt_count     = from_binary<std::uint16_t>();  // not used
        total_entries = from_binary<std::uint16_t>();  // not used
        total_length  = from_binary<std::uint16_t>();  // not used

        std::size_t meas_opt_size = from_binary<std::uint64_t>();
        for (std::size_t i = 0; i < meas_opt_size; ++i) {
            measurements_opt.emplace_back(create_bin());
        }

        std::size_t hname_size = from_binary<std::uint64_t>();
        for (std::size_t i = 0; i < hname_size; ++i) {
            auto header = from_binary_str();
            header_names.push_back(header);
        }

        // Build `odts` from `measurements_opt` so the constructor is properly initialized
        odts.clear();
        odts.reserve(measurements_opt.size());
        for (const auto& bin : measurements_opt) {
            PredefinedDaqList::odt_initializer_t odt_init;
            for (const auto& mc_obj : bin.get_entries()) {
                const auto& comps = mc_obj.get_components();
                if (comps.empty()) {
                    odt_init.emplace_back(mc_obj.get_name(), mc_obj.get_data_type());
                } else {
                    for (const auto& component : comps) {
                        odt_init.emplace_back(component.get_name(), component.get_data_type());
                    }
                }
            }
            odts.emplace_back(std::move(odt_init));
        }

        auto dl = std::make_shared<PredefinedDaqList>(name, event_num, stim, enable_timestamps, odts, priority, prescaler);
        dl->set_measurements_opt(measurements_opt);
        return dl;
    }

    McObject create_mc_object() {
        std::string           name;
        std::uint32_t         address;
        std::uint8_t          ext;
        std::uint16_t         length;
        std::string           data_type;
        std::int16_t          type_index;
        std::vector<McObject> components{};

        name                  = from_binary_str();
        address               = from_binary<std::uint32_t>();
        ext                   = from_binary<std::uint8_t>();
        length                = from_binary<std::uint16_t>();
        data_type             = from_binary_str();
        type_index            = from_binary<std::int16_t>();  // not used
        std::size_t comp_size = from_binary<std::uint64_t>();
        for (auto i = 0U; i < comp_size; i++) {
            components.push_back(create_mc_object());
        }

        return McObject(name, address, ext, length, data_type, components);
    }

    Bin create_bin() {
        std::uint16_t         size;
        std::uint16_t         residual_capacity;
        std::vector<McObject> entries{};

        size                   = from_binary<std::uint16_t>();
        residual_capacity      = from_binary<std::uint16_t>();
        std::size_t entry_size = from_binary<std::uint64_t>();
        for (auto i = 0U; i < entry_size; i++) {
            entries.push_back(create_mc_object());
        }

        return Bin(size, residual_capacity, entries);
    }

    template<typename T>
    inline T from_binary() {
        auto tmp = *reinterpret_cast<const T*>(&m_buf[m_offset]);
        m_offset += sizeof(T);
        return tmp;
    }

    inline std::string from_binary_str() {
        auto        length = from_binary<std::uint64_t>();
        std::string result;
        auto        start = m_buf.cbegin() + m_offset;

        std::copy(start, start + length, std::back_inserter(result));
        m_offset += length;
        return result;
    }

   private:

    std::string m_buf;
    std::size_t m_offset = 0;
};

class DaqListState {
   public:
    struct alignas(8) FragmentBuffer {
        std::array<blob_t, 8> bytes{};
        std::size_t received{0};
    };

    enum class state_t : std::uint8_t {
        IDLE       = 0,
        COLLECTING = 1,
        FINISHED   = 2,
        _IGNORE    = 3,  // Duplicate frame.
        _ERROR     = 4,  // Out-of-order/missing sequence/ODT number.
    };

    DaqListState(
        std::uint16_t daq_list_num, std::uint16_t num_odts, std::uint16_t total_entries, bool enable_timestamps,
        std::uint16_t initial_offset, const flatten_odts_t& flatten_odts, const Getter& getter, MeasurementParameters params,
        std::uint8_t packed_mode = 0, std::uint8_t packed_ts_mode = 0, std::uint16_t packed_sample_count = 1,
        const fragment_layout_t& fragment_layout = {}, const std::vector<McObject>& fragment_measurements = {}
    ) :
        m_daq_list_num(daq_list_num),
        m_num_odts(num_odts),
        m_total_entries(total_entries),
        m_enable_timestamps(enable_timestamps),
        m_initial_offset(initial_offset),
        m_next_odt(0),
        m_current_idx(0),
        m_timestamp0(0ULL),
        m_timestamp1(0ULL),
        m_state(state_t::IDLE),
        m_buffer{},
        m_flatten_odts(flatten_odts),
        m_getter(getter),
        m_params(params),
        m_packed_mode(packed_mode),
        m_packed_ts_mode(packed_ts_mode),
        m_packed_sample_count(packed_sample_count),
        m_fragment_layout(fragment_layout),
        m_fragment_measurements(fragment_measurements),
        m_fragment_buffers(fragment_measurements.size()) {
        m_buffer.resize(static_cast<std::size_t>(m_total_entries) * m_packed_sample_count);
    }

    state_t check_state(uint16_t odt_num) {
        if (odt_num == 0x00) {
            // "synch pulse".
            if (m_num_odts == 0x01) {
                resetSM();
                return state_t::FINISHED;
            } else {
                m_state    = state_t::COLLECTING;
                m_next_odt = 1;
                return state_t::COLLECTING;
            }
        } else if (m_state == state_t::COLLECTING) {
            if (odt_num == m_next_odt) {
                m_next_odt++;
                if (m_next_odt == m_num_odts) {
                    resetSM();
                    return state_t::FINISHED;
                }
            } else {
                resetSM();
                return state_t::_ERROR;
            }
        }
        return m_state;
    }

    bool feed(uint16_t odt_num, std::uint16_t counter, std::uint64_t timestamp, const std::string& payload, std::vector<measurement_tuple_t>& results) {
        if (!m_fragment_layout.empty() && odt_num != 0 && m_state == state_t::COLLECTING &&
            counter != static_cast<std::uint16_t>(m_previous_counter + 1)) {
            resetSM();
            return false;
        }
        auto state    = check_state(odt_num);
        auto finished = false;

        // Reset buffer index on first ODT
        if (odt_num == 0) {
            m_current_idx = 0;
            std::fill(m_fragment_buffers.begin(), m_fragment_buffers.end(), FragmentBuffer{});
        }

        if (state == state_t::COLLECTING) {
            m_previous_counter = counter;
            m_timestamp0 = timestamp;
            if (!parse_Odt(odt_num, payload)) resetSM();
        } else if (state == state_t::FINISHED) {
            m_timestamp0 = timestamp;
            if (!parse_Odt(odt_num, payload)) {
                resetSM();
                return false;
            }
            if (!m_fragment_layout.empty()) {
                for (std::size_t i = 0; i < m_fragment_buffers.size(); ++i) {
                    if (m_fragment_buffers[i].received != m_fragment_measurements[i].get_length()) {
                        resetSM();
                        return false;
                    }
                    m_buffer[i] = m_getter.reader(m_fragment_measurements[i].get_type_index(), m_fragment_buffers[i].bytes.data(), 0);
                }
            }
            add_results(results);
            finished = true;
        }
        return finished;
    }

    void discard_fragment_cycle() {
        if (!m_fragment_layout.empty()) resetSM();
    }

    void add_results(std::vector<measurement_tuple_t>& result_buffer) {
        if (m_packed_mode == 0) {
            result_buffer.emplace_back(m_daq_list_num, m_timestamp0, m_timestamp1, m_buffer);
        } else {
            // Packed mode: multiple samples.
            // In ELEMENT_GROUPED and EVENT_GROUPED, samples follow each other.
            // m_buffer contains all samples concatenated.
            // We split them back.
            std::size_t single_sample_size = m_total_entries;
            std::uint64_t event_period_ns = m_params.m_event_info.get_event_cycle_ns();

            for (std::uint16_t i = 0; i < m_packed_sample_count; ++i) {
                std::vector<measurement_value_t> sample_buffer;
                sample_buffer.reserve(single_sample_size);
                for (std::size_t j = 0; j < single_sample_size; ++j) {
                    sample_buffer.push_back(m_buffer[static_cast<std::size_t>(i) * single_sample_size + j]);
                }

                std::uint64_t reconstructed_ts1 = m_timestamp1 + (static_cast<std::uint64_t>(i) * event_period_ns);
                result_buffer.emplace_back(m_daq_list_num, m_timestamp0, reconstructed_ts1, std::move(sample_buffer));
            }
        }
    }

    void add_result(std::vector<measurement_tuple_t>& result_buffer) {
        add_results(result_buffer);
    }

    void add_result(measurement_tuple_t& result_buffer) {
        result_buffer = { m_daq_list_num, m_timestamp0, m_timestamp1, m_buffer };
    }

   protected:

    void resetSM() {
        m_state      = state_t::IDLE;
        m_next_odt   = 0;
        m_timestamp0 = 0ULL;
    }

    bool parse_Odt(uint16_t odt_num, const std::string& payload) {
        auto offset       = m_initial_offset;  // consider ID field size.
        auto payload_data = reinterpret_cast<const blob_t*>(payload.data());
        auto payload_size = std::size(payload);

        if (offset > payload_size) return false;

        if (!m_fragment_layout.empty()) {
            std::size_t needed = m_initial_offset;
            if (odt_num == 0 && m_params.m_timestamps_supported &&
                (m_params.m_ts_fixed || (m_params.m_selectable_timestamps && m_enable_timestamps))) {
                needed += m_params.m_ts_size;
            }
            if (odt_num >= m_fragment_layout.size()) return false;
            for (const auto& [index, fragment_offset, length] : m_fragment_layout[odt_num].second) {
                needed += length;
            }
            if (needed > payload_size) return false;
        }

        if (odt_num == 0) {
            if (m_packed_mode != 0) {
                // Packed mode: check if timestamp is present.
                bool ts_present = (m_packed_ts_mode & 0x01) != 0;
                std::uint8_t ts_size = 0;
                switch ((m_packed_ts_mode >> 1) & 0x03) {
                    case 0: ts_size = 1; break;
                    case 1: ts_size = 2; break;
                    case 2:
                    case 3: ts_size = 4; break;
                }
                if (ts_present) {
                    if (offset > payload_size || ts_size > payload_size - offset) return false;
                    m_timestamp1 = static_cast<std::uint64_t>(m_getter.get_timestamp(payload_data, ts_size, offset) * m_params.m_ts_scale_factor);
                    offset += ts_size;
                } else {
                    m_timestamp1 = 0ULL;
                }
            } else if (m_params.m_timestamps_supported &&
                (m_params.m_ts_fixed || (m_params.m_selectable_timestamps && m_enable_timestamps == true))) {
                if (offset > payload_size || m_params.m_ts_size > payload_size - offset) return false;
                m_timestamp1 = static_cast<std::uint64_t>(m_getter.get_timestamp(payload_data) * m_params.m_ts_scale_factor);
                offset += m_params.m_ts_size;
            } else {
                m_timestamp1 = 0ULL;
            }
        }

        if (!m_fragment_layout.empty()) {
            if (odt_num >= m_fragment_layout.size()) return false;
            for (const auto& [index, fragment_offset, length] : m_fragment_layout[odt_num].second) {
                auto& fragment = m_fragment_buffers[index];
                std::memcpy(fragment.bytes.data() + fragment_offset, payload_data + offset, length);
                fragment.received += length;
                offset += length;
            }
        } else if (m_packed_mode != 0) {
            // Packed mode parsing: multiple samples in one ODT payload.
            // ELEMENT_GROUPED: [ID] [TS] [Sample0_Sig0][Sample1_Sig0]...[SampleN_Sig0][Sample0_Sig1]...
            // EVENT_GROUPED:   [ID] [TS] [Sample0_Sig0][Sample0_Sig1]...[Sample1_Sig0][Sample1_Sig1]...

            std::size_t sample_size = m_total_entries;
            if (m_packed_mode == 1) { // ELEMENT_GROUPED
                 if (odt_num >= m_flatten_odts.size()) return false;
                 for (const auto& param : m_flatten_odts[odt_num]) {
                    const auto& [name, address, ext, size, type_index] = param;
                    for (std::uint16_t sample_idx = 0; sample_idx < m_packed_sample_count; ++sample_idx) {
                        if (offset + size > payload_size) {
                            return false;
                        }
                        if (m_current_idx >= m_total_entries) {
                            return false;
                        }
                        m_buffer[static_cast<std::size_t>(sample_idx) * sample_size + m_current_idx] = m_getter.reader(type_index, payload_data, offset);
                        offset += size;
                    }
                    m_current_idx++;
                }
            } else if (m_packed_mode == 2) { // EVENT_GROUPED
                std::size_t start_idx_for_this_odt = m_current_idx;
                for (std::uint16_t sample_idx = 0; sample_idx < m_packed_sample_count; ++sample_idx) {
                    m_current_idx = start_idx_for_this_odt;
                    if (odt_num >= m_flatten_odts.size()) return false;
                    for (const auto& param : m_flatten_odts[odt_num]) {
                        const auto& [name, address, ext, size, type_index] = param;
                        if (offset + size > payload_size) {
                            return false;
                        }
                        if (m_current_idx >= m_total_entries) {
                            return false;
                        }
                        m_buffer[static_cast<std::size_t>(sample_idx) * sample_size + m_current_idx] = m_getter.reader(type_index, payload_data, offset);
                        offset += size;
                        m_current_idx++;
                    }
                }
            }
        } else {
            if (odt_num >= m_flatten_odts.size()) return false;
            for (const auto& param : m_flatten_odts[odt_num]) {
                const auto& [name, address, ext, size, type_index] = param;

                if (offset + size > payload_size) {
                    return false;
                }

                if (m_current_idx >= m_total_entries) {
                    return false;
                }
                m_buffer[m_current_idx++] = m_getter.reader(type_index, payload_data, offset);
                offset += size;
            }
        }
        return true;
    }

   private:

    std::uint16_t                    m_daq_list_num      = 0;
    std::uint16_t                    m_num_odts          = 0;
    std::uint16_t                    m_total_entries     = 0;
    bool                             m_enable_timestamps = false;
    std::uint16_t                    m_initial_offset;
    std::uint16_t                    m_next_odt    = 0;
    std::size_t                      m_current_idx = 0;
    std::uint64_t                    m_timestamp0  = 0ULL;
    std::uint64_t                    m_timestamp1  = 0ULL;
    state_t                          m_state       = state_t::IDLE;
    std::vector<measurement_value_t> m_buffer;
    flatten_odts_t                   m_flatten_odts;
    Getter                           m_getter;
    MeasurementParameters            m_params;
    std::uint8_t                     m_packed_mode{ 0 };
    std::uint8_t                     m_packed_ts_mode{ 0 };
    std::uint16_t                    m_packed_sample_count{ 1 };
    std::uint16_t                    m_previous_counter{ 0 };
    fragment_layout_t                m_fragment_layout;
    std::vector<McObject>            m_fragment_measurements;
    std::vector<FragmentBuffer>      m_fragment_buffers;
};

auto requires_swap(std::uint8_t byte_order) -> bool {
    // INTEL(LITTLE)=0, MOTOROLA(BIG)=1
    std::endian target_byte_order = (byte_order == 1) ? std::endian::big : std::endian::little;
    return (target_byte_order != std::endian::native) ? true : false;
}

class DAQProcessor {
   public:

    explicit DAQProcessor(const MeasurementParameters& params) : m_params(params) {
        create_state_vars(params);
    }

    DAQProcessor()          = delete;
    virtual ~DAQProcessor() = default;

    std::vector<measurement_tuple_t> feed(std::uint16_t counter, std::uint64_t timestamp, const std::string& payload) noexcept {
        std::vector<measurement_tuple_t> results;
        if (payload.size() < m_params.m_id_field_size) {
            for (auto& state : m_state) state.discard_fragment_cycle();
            return results;
        }
        const auto data         = reinterpret_cast<blob_t const *>(payload.data());
        auto [daq_num, odt_num] = m_getter.get_id(data);

        if (daq_num < m_state.size()) {
            m_state[daq_num].feed(odt_num, counter, timestamp, payload, results);
        }

        return results;
    }

   private:

    void create_state_vars(const MeasurementParameters& params) noexcept {
        m_getter = Getter(requires_swap(params.m_byte_order), params.m_id_field_size, params.m_ts_size);
        m_getter.set_first_pids(params.m_daq_lists, params.m_first_pids);

        m_state.clear();
        m_state.reserve(params.m_daq_lists.size());

        for (std::uint16_t idx = 0; idx < params.m_daq_lists.size(); ++idx) {
            const auto& daq_list = params.m_daq_lists[idx];
            m_state.emplace_back(DaqListState(
                idx, daq_list->get_odt_count(), daq_list->get_total_entries(),
                daq_list->get_enable_timestamps(), params.m_id_field_size, daq_list->get_flatten_odts(),
                m_getter, params,
                daq_list->get_packed_mode(), daq_list->get_packed_ts_mode(), daq_list->get_packed_sample_count(),
                daq_list->get_fragment_layout(), daq_list->get_fragment_measurements()
            ));
        }
    }

    MeasurementParameters                  m_params;
    Getter                                 m_getter;
    std::map<std::uint16_t, std::uint16_t> m_first_pids;
    std::vector<DaqListState>              m_state;
};

class DAQPolicyBase {
   public:

    virtual ~DAQPolicyBase() {
    }

    virtual void set_parameters(const MeasurementParameters& params) noexcept {
        m_overflow_value = params.get_overflow_value();
        m_overflow_counter = 0ULL;
        // std::cout << "Overflow value: " << m_overflow_value << ", Overflow counter: " << m_overflow_counter << std::endl;
        initialize();
    }

    virtual void feed(std::uint8_t frame_cat, std::uint16_t counter, std::uint64_t timestamp, const std::string& payload) = 0;

    virtual void initialize() = 0;

    virtual void finalize() = 0;
 private:
    std::uint64_t m_overflow_value{};
    std::uint64_t m_overflow_counter{};
};

class DaqRecorderPolicy : public DAQPolicyBase {
   public:

    ~DaqRecorderPolicy() {
        finalize();
    }

    DaqRecorderPolicy() = default;

    void set_parameters(const MeasurementParameters& params) noexcept override {
        m_params = params;
        DAQPolicyBase::set_parameters(params);
    }

    void feed(std::uint8_t frame_cat, std::uint16_t counter, std::uint64_t timestamp, const std::string& payload) override {
        if (frame_cat != static_cast<std::uint8_t>(FrameCategory::DAQ) || (!m_initialized)) {
            // Only record DAQ frames for now.
			// also make sure policy is initialized.
            return;
        }
        m_writer->add_frame(frame_cat, counter, timestamp, static_cast<std::uint16_t>(payload.size()), payload.c_str());
    }

    void create_writer(const std::string& file_name, std::uint32_t prealloc, std::uint32_t chunk_size, std::string_view metadata) {
        m_writer = std::make_unique<XcpLogFileWriter>(file_name, prealloc, chunk_size, metadata);
    }

    void initialize() override {
        m_initialized = true;
    }

    void finalize() override {
        if (!m_initialized) {
            return;
        }
        m_writer->finalize();
        m_initialized = false;
    }

   private:

    std::unique_ptr<XcpLogFileWriter> m_writer{ nullptr };
    MeasurementParameters             m_params;
    bool                              m_initialized{ false };
};

class DaqTimeTracker {
public:

    DaqTimeTracker(std::uint64_t overflow_value) : m_overflow_value(overflow_value), m_overflow_counter(0ULL), m_previous_timestamp(0ULL) {
		m_ts_base_set=false;
		m_ts0_base=0ULL; m_ts1_base=0ULL;
		//std::cout << "\tOverflow value: " << overflow_value << "\n";
	}

    std::pair<std::uint64_t,std::uint64_t> normalize(std::uint64_t ts0, std::uint64_t ts1) noexcept {

		if (m_previous_timestamp > ts1) {
			m_overflow_counter++;
		}
		m_previous_timestamp = ts1;

        if (!m_ts_base_set) {
            m_ts0_base = ts0;
            m_ts1_base = ts1;
            m_ts_base_set = true;
			// std::cout << "\tSet ts0: " << ts0 << " ts1:" << ts1 << "\n";
        }
		// std::cout << "\t\tts0: " << ts0 << " Base: " << m_ts0_base << "  ts1: " << ts1 << " Base: " << m_ts1_base << "\n";
        return {ts0 - m_ts0_base, (ts1 - m_ts1_base) + (m_overflow_value * m_overflow_counter) };
    }
    std::uint64_t overflow_value() const noexcept {
        return m_overflow_value;
    }

private:

    std::uint64_t m_overflow_value{};
    std::uint64_t m_overflow_counter{};
    std::uint64_t m_previous_timestamp{};
    bool m_ts_base_set{false};
    std::uint64_t m_ts0_base{0ULL};
    std::uint64_t m_ts1_base{0ULL};
};


class DaqOnlinePolicy : public DAQPolicyBase {
   public:

    ~DaqOnlinePolicy() {
    }

    DaqOnlinePolicy() = default;

    void set_parameters(const MeasurementParameters& params) noexcept {
        m_decoder = std::make_unique<DAQProcessor>(params);
		for (auto idx=0; idx < params.get_daq_lists().size(); ++idx) {
            m_overflows.emplace_back(DaqTimeTracker(params.get_overflow_value()));
        }
        DAQPolicyBase::set_parameters(params);
    }

    virtual void on_daq_list(
        std::uint16_t daq_list_num, std::uint64_t timestamp0, std::uint64_t timestamp1,
        const std::vector<measurement_value_t>& measurement
    ) = 0;

    void feed(std::uint8_t frame_cat, std::uint16_t counter, std::uint64_t timestamp, const std::string& payload) override {
        if (frame_cat != static_cast<std::uint8_t>(FrameCategory::DAQ)) {
            return;
        }
        std::vector<measurement_tuple_t> results = m_decoder->feed(counter, timestamp, payload);
        for (const auto& result : results) {
            const auto daq_list = std::get<0>(result);
            const auto ts0      = std::get<1>(result);
            const auto ts1      = std::get<2>(result);
            const auto& meas    = std::get<3>(result);

            auto& overflow = m_overflows[daq_list];

            auto norm = overflow.normalize(ts0, ts1);
            auto norm_ts0 = norm.first;
            auto norm_ts1 = norm.second;

            on_daq_list(daq_list, norm_ts0, norm_ts1, meas);
        }
    }

    virtual void initialize() {
    }

    virtual void finalize() {
    }

   private:

    std::unique_ptr<DAQProcessor> m_decoder;
	std::vector<DaqTimeTracker>   m_overflows;
};


class XcpLogFileDecoder {
   public:

    explicit XcpLogFileDecoder(const std::string& file_name) : m_reader(file_name) {
        auto metadata = m_reader.get_metadata();
        if (metadata != "") {
            auto des  = Deserializer(metadata);
            m_params  = des.run();

            for (auto idx=0; idx < m_params.get_daq_lists().size(); ++idx) {
                m_overflows.emplace_back(DaqTimeTracker(m_params.get_overflow_value()));
            }

            m_decoder = std::make_unique<DAQProcessor>(m_params);
        } else {
            throw std::runtime_error("XcpLogFileDecoder: missing metadata.");
        }
    }

    XcpLogFileDecoder()          = delete;
    virtual ~XcpLogFileDecoder() = default;

    virtual void initialize() {
    }

    virtual void finalize() {
    }

    void run() {
        initialize();
        const auto converter = [](const blob_t* in_str, std::size_t length) -> std::string {
            std::string result;
            result.resize(length);

            for (std::size_t idx = 0; idx < length; ++idx) {
                result[idx] = static_cast<char>(in_str[idx]);
            }

            return result;
        };

        while (true) {
            const auto& block = m_reader.next_block();
            if (!block) {
                finalize();
                return;
            }

            for (const auto& [frame_cat, counter, timestamp, length, payload] : block.value()) {
                auto str_data = converter(payload.data(), std::size(payload));
                if (frame_cat != static_cast<std::uint8_t>(FrameCategory::DAQ)) {
                    continue;
                }
                std::vector<measurement_tuple_t> results = m_decoder->feed(counter, timestamp, str_data);
                for (const auto& result : results) {
                    const auto daq_list = std::get<0>(result);
                    const auto ts0      = std::get<1>(result);
                    const auto ts1      = std::get<2>(result);
                    const auto& meas    = std::get<3>(result);

                    auto& overflow = m_overflows[daq_list];

                    auto norm = overflow.normalize(ts0, ts1);
                    auto norm_ts0 = norm.first;
                    auto norm_ts1 = norm.second;

                    on_daq_list(daq_list, norm_ts0, norm_ts1, meas);
                }
            }
        }
        return;
    }

    virtual void on_daq_list(
        std::uint16_t daq_list_num, std::uint64_t timestamp0, std::uint64_t timestamp1,
        const std::vector<measurement_value_t>& measurement
    ) = 0;

    MeasurementParameters get_parameters() const {
        return m_params;
    }

    auto get_daq_lists() const {
        return m_params.m_daq_lists;
    }

    auto get_header() const {
        return m_reader.get_header();
    }

   private:

    XcpLogFileReader              m_reader;
    std::unique_ptr<DAQProcessor> m_decoder;
    MeasurementParameters         m_params;
    std::vector<DaqTimeTracker>   m_overflows;
};

#endif  // RECORDER_UNFOLDER_HPP
