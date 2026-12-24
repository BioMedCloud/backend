from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class MockConfigContent(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: Literal["mock"]

    some_param: Annotated[int, Field(ge=0, le=100)]
    some_other_param: Annotated[float, Field(ge=0, le=1)] = 0.5


class TwoDGaussianConfigContent(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: Literal["two_d_gaussian"]

    # using Annotated is recommended by FastAPI
    pixel_size: Annotated[float, Field(ge=0.05, le=1)]
    psf_sigma: Annotated[float, Field(ge=0.1, le=5)] = 1
    subregion_size: Annotated[int, Field(ge=2, le=40)] = 3
    intensity_threshold: Annotated[float, Field(ge=3, le=40)] = 3
    distance_threshold: Annotated[float, Field(ge=3, le=40)] = 3
    amplify_factor: Annotated[float, Field(ge=1, le=20)] = 10
    super_resolution_image_rendering_sigma: Annotated[float, Field(ge=0.1, le=10)] = 0.3
    contrast_stretching_percentile: Annotated[float, Field(ge=0.1, le=100)] = 99


class InsprBiplaneConfigContent(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: Literal["inspr_biplane"]

    pixel_size: Annotated[float, Field(ge=0.01, le=1.0)]
    biplane_distance: Annotated[float, Field(ge=-2.0, le=2.0)]

    gain: Annotated[float | None, Field(ge=0.0, le=100.0)] = None
    offset: Annotated[float | None, Field(ge=0.0, le=10000.0)] = None

    numerical_aperture: Annotated[float, Field(ge=0.5, le=1.6)] = 1.35
    emission_wavelength: Annotated[float, Field(ge=0.3, le=1.0)] = 0.635
    refractive_index: Annotated[float, Field(ge=1.0, le=1.6)] = 1.406
    n_med: Annotated[float, Field(ge=1.0, le=1.6)] = 1.352
    false_positive_rate: Annotated[float, Field(ge=1e-12, le=0.01)] = 1e-9

    subregion_size: Annotated[int, Field(ge=5, le=41)] = 11
    subregion_size_model_generation: Annotated[int, Field(ge=11, le=64)] = 32
    min_pixels: Annotated[int, Field(ge=1, le=50)] = 5
    max_pixels: Annotated[int, Field(ge=1, le=200)] = 15
    min_distance: Annotated[int, Field(ge=1, le=50)] = 8
    batch_size: Annotated[int, Field(ge=100, le=10000)] = 2000
    amplify_factor: Annotated[int, Field(ge=1, le=100)] = 10
    super_resolution_image_rendering_sigma: Annotated[float, Field(ge=0.1, le=20.0)] = 2.0
    contrast_stretching_percentile: Annotated[int, Field(ge=50, le=100)] = 99
