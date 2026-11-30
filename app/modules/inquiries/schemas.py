from datetime import date
import re
from typing import Literal

from pydantic import ConfigDict, Field, field_validator, model_validator

from app.modules.auth.schemas import EmailInput, Input
from app.modules.finance.business_date import business_today

InquiryStatus = Literal['SUBMITTED', 'CONTACTED', 'SHORTLISTED', 'APPROVED', 'CONVERTED', 'REJECTED', 'WITHDRAWN']
ApplicantType = Literal['STUDENT', 'WORKING_PROFESSIONAL', 'STAFF_APPLICANT', 'OTHER']
Gender = Literal['MALE', 'FEMALE', 'OTHER', 'PREFER_NOT_TO_SAY']


class Contact(EmailInput):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, hide_input_in_errors=True)
    firstName: str = Field(min_length=1, max_length=60)
    lastName: str = Field(min_length=1, max_length=60)
    phone: str = Field(pattern=r'^\d{10}$')


class RoomInquiry(Contact):
    propertyId: str | None = Field(None, max_length=64)
    roomId: str = Field(min_length=1, max_length=64)
    bedId: str | None = Field(None, min_length=1, max_length=64)
    preferredMoveIn: date | None = None
    message: str = Field(min_length=8, max_length=2000)
    applicantType: Literal['STUDENT', 'WORKING_PROFESSIONAL'] | None = None
    gender: Gender | None = None

    @model_validator(mode='after')
    def phase_seven_fields(self):
        if (self.applicantType is None) != (self.gender is None):
            raise ValueError('Provide the applicant type and gender together.')
        if self.applicantType and self.preferredMoveIn and self.preferredMoveIn < business_today():
            raise ValueError('Expected move-in date cannot be in the past.')
        return self


class GeneralInquiry(EmailInput):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, hide_input_in_errors=True)
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(max_length=10)
    gender: Gender
    applicantType: ApplicantType
    preferredCity: str | None = Field(None, min_length=1, max_length=100)
    propertyId: str | None = Field(None, min_length=1, max_length=64)
    preferredMoveIn: date | None = None
    interestedJobRole: Literal['WARDEN', 'ACCOUNTANT', 'MAINTENANCE', 'SECURITY', 'OTHER'] | None = None
    message: str = Field('', max_length=2000)

    @field_validator('phone', mode='before')
    @classmethod
    def mobile(cls, value):
        if not isinstance(value, str) or len(value) > 32:
            raise ValueError('Enter a valid Indian mobile number.')
        number = re.sub(r'[\s()-]', '', value)
        if number.startswith('+91'):
            number = number[3:]
        if not re.fullmatch(r'[6-9][0-9]{9}', number):
            raise ValueError('Enter a valid Indian mobile number.')
        return number

    @model_validator(mode='after')
    def preferences(self):
        accommodation = self.applicantType in {'STUDENT', 'WORKING_PROFESSIONAL'}
        if not accommodation and (self.propertyId or self.preferredMoveIn):
            raise ValueError('Property and move-in preferences apply only to accommodation inquiries.')
        if self.applicantType == 'OTHER' and self.preferredCity:
            raise ValueError('Location does not apply to this applicant type.')
        if self.interestedJobRole and self.applicantType != 'STAFF_APPLICANT':
            raise ValueError('Job preference applies only to staff applicants.')
        if self.preferredMoveIn and self.preferredMoveIn < business_today():
            raise ValueError('Expected move-in date cannot be in the past.')
        return self


class StatusInput(Input):
    status: InquiryStatus
    note: str | None = Field(None, max_length=2000)
